#!/usr/bin/env node
/**
 * Re-embed all RAG collection files into pgvector.
 *
 * Run inside LibreChat container:
 *   docker cp scripts/reembed-files.cjs LibreChat:/app/
 *   docker exec LibreChat node /app/reembed-files.cjs
 *
 * Logs every file to /app/uploads/reembed-report.jsonl
 */

// Must be first - registers ~/ path alias pointing to /app/api/
require('module-alias').addAliases({ '~': '/app/api' });

// Load .env
require('dotenv').config({ path: '/app/.env' });

const fs = require('fs');
const path = require('path');
const axios = require('axios');
const FormData = require('form-data');
const jwt = require('jsonwebtoken');

const { Files, RAGCollection } = require('~/models');
const { connectDb } = require('~/db');
const { llmGatewayService } = require('~/server/services/LLMGateway/main');

const RAG_API_URL = process.env.RAG_API_URL || 'http://rag_api:8000';
const HEBREW_DOCLING_URL = process.env.HEBREW_DOCLING_API_URL || 'http://hebrew-docling:8001';
const UPLOADS_DIR = process.env.UPLOADS_DIR || '/app/uploads';
const REPORT_FILE = '/app/uploads/reembed-report.jsonl';

/**
 * Chunk text (matches api/server/controllers/rag/files.js chunkText)
 */
function chunkText(text, maxChunkLength = 1024, chunkOverlap = 50, separator = '\n') {
  const chunks = [];
  const paragraphs = text.split(separator);
  let currentChunk = '';
  for (const paragraph of paragraphs) {
    if (currentChunk.length + paragraph.length + separator.length <= maxChunkLength) {
      currentChunk += (currentChunk ? separator : '') + paragraph;
    } else {
      if (currentChunk) chunks.push(currentChunk.trim());
      if (paragraph.length > maxChunkLength) {
        const words = paragraph.split(' ');
        currentChunk = '';
        for (const word of words) {
          if (currentChunk.length + word.length + 1 <= maxChunkLength) {
            currentChunk += (currentChunk ? ' ' : '') + word;
          } else {
            if (currentChunk) chunks.push(currentChunk.trim());
            currentChunk = word;
          }
        }
      } else {
        currentChunk = paragraph;
      }
    }
  }
  if (currentChunk) chunks.push(currentChunk.trim());
  return chunks;
}

/**
 * Extract text from PDF using Hebrew Docling first, then rag_api fallback.
 */
async function extractPDFText(filePath, filename) {
  // Try hebrew-docling-service first
  try {
    const formData = new FormData();
    formData.append('file', fs.createReadStream(filePath), { filename });
    formData.append('clean', 'true');
    formData.append('post_process', 'true');
    formData.append('normalize_numbers', 'true');

    const resp = await axios.post(`${HEBREW_DOCLING_URL}/extract`, formData, {
      headers: formData.getHeaders(),
      timeout: 600000,
    });
    if (resp.data?.markdown) return { text: resp.data.markdown, method: 'hebrew-docling' };
    if (resp.data?.raw_text) return { text: resp.data.raw_text, method: 'hebrew-docling-raw' };
  } catch (e) {
    console.warn(`  \u26A0 Hebrew Docling failed for ${filename}: ${e.message}`);
  }

  // Fallback: rag_api text extraction with JWT auth
  try {
    const token = jwt.sign({ sub: 'reembed-script', iat: Math.floor(Date.now() / 1000) },
      process.env.JWT_SECRET || 'default-secret-change-in-production',
      { algorithm: 'HS256' });
    const formData = new FormData();
    formData.append('file_id', path.basename(filePath, path.extname(filePath)));
    formData.append('file', fs.createReadStream(filePath), { filename });
    formData.append('entity_id', 'reembed');

    const resp = await axios.post(`${RAG_API_URL}/text`, formData, {
      headers: { ...formData.getHeaders(), Authorization: `Bearer ${token}` },
      timeout: 120000,
    });
    if (resp.data?.text) return { text: resp.data.text, method: 'rag_api' };
  } catch (e) {
    console.error(`  \u2717 rag_api extraction also failed for ${filename}: ${e.message}`);
  }
  return { text: '', method: 'failed' };
}

/**
 * Extract text from non-PDF file using rag_api with JWT auth.
 */
async function extractFileText(filePath, filename) {
  try {
    const token = jwt.sign({ sub: 'reembed-script', iat: Math.floor(Date.now() / 1000) },
      process.env.JWT_SECRET || 'default-secret-change-in-production',
      { algorithm: 'HS256' });
    const formData = new FormData();
    formData.append('file_id', path.basename(filePath, path.extname(filePath)));
    formData.append('file', fs.createReadStream(filePath), { filename });
    formData.append('entity_id', 'reembed');

    const resp = await axios.post(`${RAG_API_URL}/text`, formData, {
      headers: { ...formData.getHeaders(), Authorization: `Bearer ${token}` },
      timeout: 120000,
    });
    if (resp.data?.text) return { text: resp.data.text, method: 'rag_api' };
  } catch (e) {
    console.error(`  \u2717 rag_api extraction failed for ${filename}: ${e.message}`);
  }
  return { text: '', method: 'failed' };
}

function logResult(entry) {
  const line = JSON.stringify({
    ...entry,
    timestamp: new Date().toISOString(),
  }) + '\n';
  fs.appendFileSync(REPORT_FILE, line, 'utf-8');
  process.stdout.write(line);
}

async function processFile(file, collection) {
  const filePath = path.join(UPLOADS_DIR, 'rag', file.collection_id, file.file_id);
  const ext = path.extname(file.filename).toLowerCase();
  const startTime = Date.now();

  const summary = {
    file_id: file.file_id,
    filename: file.filename,
    collection_id: file.collection_id,
    collection_name: collection?.name || 'unknown',
  };

  process.stdout.write(`\n[${file.collection_id.substring(0,8)}] ${file.filename} ... `);

  // Check file on disk
  if (!fs.existsSync(filePath)) {
    console.error('\u2717 FILE NOT ON DISK');
    logResult({ ...summary, status: 'failed', reason: 'FILE_NOT_ON_DISK', duration_ms: Date.now() - startTime });
    return false;
  }

  // Extract text
  let fileContent, extractionMethod;
  if (ext === '.pdf') {
    const r = await extractPDFText(filePath, file.filename);
    fileContent = r.text; extractionMethod = r.method;
  } else if (['.txt', '.md', '.csv', '.json'].includes(ext)) {
    fileContent = fs.readFileSync(filePath, 'utf-8');
    extractionMethod = 'direct';
  } else {
    const r = await extractFileText(filePath, file.filename);
    fileContent = r.text; extractionMethod = r.method;
  }

  if (!fileContent || fileContent.trim().length === 0) {
    console.error('\u2717 NO TEXT');
    logResult({ ...summary, status: 'failed', reason: 'NO_TEXT_EXTRACTED', extraction_method: extractionMethod, duration_ms: Date.now() - startTime });
    return false;
  }

  // Chunk
  const chunks = chunkText(fileContent);

  // Embed via LLM Gateway
  try {
    const embedResult = await llmGatewayService.embedTexts(chunks, collection.embedding_model_id);
    if (!embedResult.success || !embedResult.embeddings || embedResult.embeddings.length === 0) {
      throw new Error(embedResult.error || 'No embeddings returned');
    }

    // Store in pgvector via /embeddings/store (custom endpoint for pre-computed vectors)
    const token = jwt.sign({ sub: 'reembed-script', iat: Math.floor(Date.now() / 1000) },
      process.env.JWT_SECRET || 'default-secret-change-in-production',
      { algorithm: 'HS256' });

    const storeResp = await axios.post(`${RAG_API_URL}/embeddings/store`, {
      file_id: file.file_id,
      collection_id: file.collection_id,
      user_id: String(file.user || 'reembed-script'),
      chunks: chunks.map((chunk, i) => ({
        content: chunk,
        embedding: embedResult.embeddings[i],
        chunk_index: i,
      })),
    }, {
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      timeout: 120000,
    });

    if (storeResp.status !== 200) throw new Error(`Storage responded ${storeResp.status}`);

    // Update MongoDB
    await Files.updateOne({ file_id: file.file_id }, {
      embedding_status: 'completed',
      embedding_progress: 100,
      chunk_count: chunks.length,
      word_count: fileContent.split(/\s+/).length,
    });

    const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
    console.log(`\u2713 ${chunks.length} chunks, ${extractionMethod} (${elapsed}s)`);
    logResult({ ...summary, status: 'completed', chunks: chunks.length, chars: fileContent.length,
      extraction_method: extractionMethod, duration_ms: Date.now() - startTime });
    return true;

  } catch (embedError) {
    console.error(`\u2717 ${embedError.message}`);
    logResult({ ...summary, status: 'failed', reason: 'EMBEDDING_FAILED', error: embedError.message,
      extraction_method: extractionMethod, duration_ms: Date.now() - startTime });
    return false;
  }
}

async function main() {
  console.log('='.repeat(56));
  console.log('  RAG RE-EMBED SCRIPT');
  console.log('  Report: ' + REPORT_FILE);
  console.log('='.repeat(56) + '\n');

  // Connect to MongoDB
  console.log('Connecting to MongoDB...');
  await connectDb();
  console.log('Connected.\n');

  // Fresh report
  try { fs.unlinkSync(REPORT_FILE); } catch (e) { /* ignore */ }
  fs.writeFileSync(REPORT_FILE, '', 'utf-8');

  // Get collections
  const collections = await RAGCollection.find({}).lean();
  console.log('Collections:\n');
  collections.forEach(c => console.log(`  [${c.collection_id.substring(0,8)}] ${c.name} (model: ${c.embedding_model_id || 'default'})`));

  let total = { success: 0, failed: 0, skipped: 0 };

  for (const collection of collections) {
    const files = await Files.find({ collection_id: collection.collection_id }).lean();
    console.log(`\n${'='.repeat(56)}`);
    console.log(`  ${collection.name} (${collection.collection_id}) - ${files.length} files`);
    console.log(`${'='.repeat(56)}\n`);

    for (const file of files) {
      if (file.embedding_status === 'pending') {
        process.stdout.write(`[SKIP] ${file.filename} (pending)\n`);
        total.skipped++;
        continue;
      }
      const ok = await processFile(file, collection);
      if (ok) total.success++; else total.failed++;
    }
  }

  console.log(`\n${'='.repeat(56)}`);
  console.log('  RE-EMBED COMPLETE');
  console.log(`${'='.repeat(56)}`);
  console.log(`  Success: ${total.success}`);
  console.log(`  Failed:  ${total.failed}`);
  console.log(`  Skipped: ${total.skipped}`);
  console.log(`  Report:  ${REPORT_FILE}`);
  console.log(`${'='.repeat(56)}`);
  process.exit(0);
}

main().catch(err => { console.error('FATAL:', err); process.exit(1); });
