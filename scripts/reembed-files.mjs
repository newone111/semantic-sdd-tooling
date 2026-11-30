#!/usr/bin/env node
/**
 * Re-embed all RAG collection files into pgvector.
 *
 * This script runs INSIDE the LibreChat container via:
 *   docker exec -i LibreChat node /app/scripts/reembed-files.mjs
 *
 * It reads files from disk (uploads/rag/{collection_id}/{file_id}),
 * extracts text via Hebrew Docling (with rag_api fallback),
 * chunks the text, creates embeddings via LLM Gateway,
 * stores them in pgvector, and updates MongoDB.
 *
 * EVERY file processed is logged with timestamp + status.
 */

import fs from 'fs';
import path from 'path';
import { createRequire } from 'module';
import axios from 'axios';

// Module alias setup (matches api/package.json _moduleAliases: {"~": "."})
const require = createRequire(import.meta.url);
require('module-alias/register');

// Now we can use ~/ paths
const { Files, RAGCollection } = require('~/models');
const { llmGatewayService } = require('~/server/services/LLMGateway/main');

const RAG_API_URL = process.env.RAG_API_URL || 'http://rag_api:8000';
const HEBREW_DOCLING_URL = process.env.HEBREW_DOCLING_API_URL || 'http://hebrew-docling:8001';
const UPLOADS_DIR = process.env.UPLOADS_DIR || '/app/uploads';
const REPORT_FILE = process.env.REPORT_FILE || '/app/uploads/reembed-report.jsonl';

/**
 * Chunk text into segments for embedding.
 * Matches the logic in api/server/controllers/rag/files.js
 */
function chunkText(text, maxChunkLength = 1024, chunkOverlap = 50, separator = '\n') {
  const chunks = [];
  const paragraphs = text.split(separator);
  let currentChunk = '';
  for (const paragraph of paragraphs) {
    if (currentChunk.length + paragraph.length + separator.length <= maxChunkLength) {
      currentChunk += (currentChunk ? separator : '') + paragraph;
    } else {
      if (currentChunk) {
        chunks.push(currentChunk.trim());
      }
      if (paragraph.length > maxChunkLength) {
        const words = paragraph.split(' ');
        currentChunk = '';
        for (const word of words) {
          if (currentChunk.length + word.length + 1 <= maxChunkLength) {
            currentChunk += (currentChunk ? ' ' : '') + word;
          } else {
            if (currentChunk) {
              chunks.push(currentChunk.trim());
            }
            currentChunk = word;
          }
        }
      } else {
        currentChunk = paragraph;
      }
    }
  }
  if (currentChunk) {
    chunks.push(currentChunk.trim());
  }
  return chunks;
}

/**
 * Extract text from a PDF file, trying Hebrew Docling first, then rag_api fallback.
 */
async function extractPDFText(filePath, filename) {
  // Try hebrew-docling-service first
  try {
    const FormData = (await import('form-data')).default;
    const formData = new FormData();
    formData.append('file', fs.createReadStream(filePath), { filename });
    formData.append('clean', 'true');
    formData.append('post_process', 'true');
    formData.append('normalize_numbers', 'true');

    const resp = await axios.post(`${HEBREW_DOCLING_URL}/extract`, formData, {
      headers: formData.getHeaders(),
      timeout: 600000,
    });

    if (resp.data?.markdown) {
      return { text: resp.data.markdown, method: 'hebrew-docling' };
    }
    if (resp.data?.raw_text) {
      return { text: resp.data.raw_text, method: 'hebrew-docling-raw' };
    }
  } catch (e) {
    console.warn(`  ⚠ Hebrew Docling failed for ${filename}: ${e.message}`);
  }

  // Fallback: rag_api text extraction
  try {
    const FormData = (await import('form-data')).default;
    const formData = new FormData();
    const fileBuffer = fs.readFileSync(filePath);
    formData.append('file_id', path.basename(filePath, path.extname(filePath)));
    formData.append('file', fileBuffer, { filename });
    formData.append('entity_id', 'reembed');

    const resp = await axios.post(`${RAG_API_URL}/text`, formData, {
      headers: formData.getHeaders(),
      timeout: 120000,
    });

    if (resp.data?.text) {
      return { text: resp.data.text, method: 'rag_api' };
    }
  } catch (e) {
    console.error(`  ✗ rag_api extraction also failed for ${filename}: ${e.message}`);
  }

  return { text: '', method: 'failed' };
}

/**
 * Extract text from a non-PDF file using rag_api.
 */
async function extractFileText(filePath, filename) {
  try {
    const FormData = (await import('form-data')).default;
    const formData = new FormData();
    formData.append('file_id', path.basename(filePath, path.extname(filePath)));
    formData.append('file', fs.createReadStream(filePath), { filename });
    formData.append('entity_id', 'reembed');

    const resp = await axios.post(`${RAG_API_URL}/text`, formData, {
      headers: formData.getHeaders(),
      timeout: 120000,
    });

    if (resp.data?.text) {
      return { text: resp.data.text, method: 'rag_api' };
    }
  } catch (e) {
    console.error(`  ✗ rag_api extraction failed for ${filename}: ${e.message}`);
  }

  return { text: '', method: 'failed' };
}

/**
 * Log a file processing result to the report file.
 */
function logResult(entry) {
  const line = JSON.stringify({
    ...entry,
    timestamp: new Date().toISOString(),
  }) + '\n';
  fs.appendFileSync(REPORT_FILE, line, 'utf-8');
  return line;
}

/**
 * Re-embed a single file.
 */
async function processFile(file, collection) {
  const filePath = path.join(UPLOADS_DIR, 'rag', file.collection_id, file.file_id);
  const ext = path.extname(file.filename).toLowerCase();
  const startTime = Date.now();

  console.log(`\n--- Processing: ${file.filename} (${file.file_id}) ---`);

  // Step 1: Check file exists on disk
  if (!fs.existsSync(filePath)) {
    console.error(`  ✗ File not found on disk: ${filePath}`);
    logResult({
      file_id: file.file_id,
      filename: file.filename,
      collection_id: file.collection_id,
      collection_name: collection?.name || 'unknown',
      status: 'failed',
      reason: 'FILE_NOT_ON_DISK',
      duration_ms: Date.now() - startTime,
    });
    return false;
  }

  // Step 2: Extract text
  let fileContent, extractionMethod;
  if (ext === '.pdf') {
    const result = await extractPDFText(filePath, file.filename);
    fileContent = result.text;
    extractionMethod = result.method;
  } else if (['.txt', '.md', '.csv', '.json'].includes(ext)) {
    fileContent = fs.readFileSync(filePath, 'utf-8');
    extractionMethod = 'direct';
  } else {
    const result = await extractFileText(filePath, file.filename);
    fileContent = result.text;
    extractionMethod = result.method;
  }

  if (!fileContent || fileContent.trim().length === 0) {
    console.error(`  ✗ No text extracted`);
    logResult({
      file_id: file.file_id,
      filename: file.filename,
      collection_id: file.collection_id,
      collection_name: collection?.name || 'unknown',
      status: 'failed',
      reason: 'NO_TEXT_EXTRACTED',
      extraction_method: extractionMethod,
      duration_ms: Date.now() - startTime,
    });
    return false;
  }

  console.log(`  ✓ Extracted ${fileContent.length} chars (method: ${extractionMethod})`);

  // Step 3: Chunk text
  const chunks = chunkText(fileContent);
  console.log(`  → ${chunks.length} chunks`);

  // Step 4: Create embeddings via LLM Gateway
  try {
    const embedResult = await llmGatewayService.embedTexts(chunks, collection.embedding_model_id);

    if (!embedResult.success || !embedResult.embeddings || embedResult.embeddings.length === 0) {
      throw new Error(embedResult.error || 'Failed to create embeddings');
    }

    console.log(`  ✓ Created ${embedResult.embeddings.length} embeddings`);
    console.log(`    (model: ${collection.embedding_model_id}, first embedding dim: ${embedResult.embeddings[0]?.length || 'N/A'})`);

    // Step 5: Store embeddings in pgvector via rag_api
    const jwt = require('jsonwebtoken');
    const jwtSecret = process.env.JWT_SECRET || 'default-secret-change-in-production';
    const token = jwt.sign({ sub: 'reembed-script', iat: Math.floor(Date.now() / 1000) }, jwtSecret, {
      algorithm: 'HS256',
    });

    const storeResp = await axios.post(
      `${RAG_API_URL}/embed`,
      {
        file_id: file.file_id,
        collection_id: file.collection_id,
        user_id: file.user?.toString() || 'reembed-script',
        chunks: chunks.map((chunk, i) => ({
          content: chunk,
          embedding: embedResult.embeddings[i],
          chunk_index: i,
        })),
      },
      {
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        timeout: 120000,
      },
    );

    if (storeResp.status !== 200) {
      throw new Error(`RAG API storage failed: ${storeResp.status}`);
    }

    console.log(`  ✓ Stored ${chunks.length} embeddings in pgvector`);

    // Step 6: Update MongoDB
    await Files.updateOne(
      { file_id: file.file_id },
      {
        embedding_status: 'completed',
        embedding_progress: 100,
        chunk_count: chunks.length,
        word_count: fileContent.split(/\s+/).length,
      },
    );

    console.log(`  ✓ MongoDB status updated to 'completed'`);

    logResult({
      file_id: file.file_id,
      filename: file.filename,
      collection_id: file.collection_id,
      collection_name: collection?.name || 'unknown',
      status: 'completed',
      chunks: chunks.length,
      chars: fileContent.length,
      extraction_method: extractionMethod,
      duration_ms: Date.now() - startTime,
    });

    return true;
  } catch (embedError) {
    console.error(`  ✗ Embedding failed: ${embedError.message}`);

    logResult({
      file_id: file.file_id,
      filename: file.filename,
      collection_id: file.collection_id,
      collection_name: collection?.name || 'unknown',
      status: 'failed',
      reason: 'EMBEDDING_FAILED',
      error: embedError.message,
      extraction_method: extractionMethod,
      duration_ms: Date.now() - startTime,
    });

    return false;
  }
}

/**
 * Main entry point.
 */
async function main() {
  console.log('========================================');
  console.log('  RAG Re-embed Script');
  console.log(`  Report: ${REPORT_FILE}`);
  console.log(`  Uploads: ${UPLOADS_DIR}`);
  console.log('========================================\n');

  // Initialize report file
  if (fs.existsSync(REPORT_FILE)) {
    fs.unlinkSync(REPORT_FILE);
  }
  fs.writeFileSync(REPORT_FILE, '', 'utf-8');

  // Get all collections
  const collections = await RAGCollection.find({}).lean();
  console.log(`Found ${collections.length} collections:\n`);
  collections.forEach(c => console.log(`  ${c.name} (${c.collection_id})`));

  let totalSuccess = 0;
  let totalFailed = 0;
  let totalSkipped = 0;

  for (const collection of collections) {
    const files = await Files.find({ collection_id: collection.collection_id }).lean();
    console.log(`\n═══════════════════════════════════════`);
    console.log(`  Collection: ${collection.name}`);
    console.log(`  Files: ${files.length}`);
    console.log(`═══════════════════════════════════════\n`);

    let colSuccess = 0;
    let colFailed = 0;
    let colSkipped = 0;

    for (const file of files) {
      // Skip files with 'pending' status (already processing or never embedded)
      if (file.embedding_status === 'pending') {
        console.log(`  - Skipping ${file.filename} (status: pending)`);
        colSkipped++;
        totalSkipped++;
        continue;
      }

      const ok = await processFile(file, collection);
      if (ok) {
        colSuccess++;
        totalSuccess++;
      } else {
        colFailed++;
        totalFailed++;
      }
    }

    console.log(`\n  ── ${collection.name} results: ${colSuccess} success, ${colFailed} failed, ${colSkipped} skipped`);
  }

  // Summary
  console.log(`\n========================================`);
  console.log(`  RE-EMBED COMPLETE`);
  console.log(`========================================`);
  console.log(`  Total success: ${totalSuccess}`);
  console.log(`  Total failed:  ${totalFailed}`);
  console.log(`  Total skipped: ${totalSkipped}`);
  console.log(`  Report file:   ${REPORT_FILE}`);
  console.log(`========================================\n`);
}

main().catch(err => {
  console.error('FATAL:', err);
  process.exit(1);
});
