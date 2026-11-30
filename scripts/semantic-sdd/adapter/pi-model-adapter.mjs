#!/usr/bin/env node
/**
 * PiBackedChatModel — delegates inference to pi-bolt subprocess.
 *
 * Implements the subset of LangChain BaseChatModel that Leafi actually calls:
 *   - bindTools(tools) → returns a new instance with tools attached
 *   - invoke(messages, options) → spawns pi-bolt --print, parses output
 *
 * No API keys are extracted or injected; pi-bolt uses Pi's stored credentials.
 * Tool schemas are serialized into the system prompt since pi-bolt --print
 * does not accept native tool definitions on the CLI.
 */

import { execFile } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { deterministicInvoke } from './deterministic-test-transport.mjs';

const PI_BOLT = process.env.PI_BOLT_PATH || 'pi-bolt';
const TEST_TRANSPORT = process.env.SEMANTIC_SDD_TEST_TRANSPORT || '';

/**
 * Convert a LangChain BaseMessage[] into a flat text prompt suitable for
 * pi-bolt --print. System messages become a preamble; user/assistant/tool
 * messages are labeled so the model can follow conversation structure.
 */
function messagesToPrompt(messages) {
  const parts = [];
  for (const msg of messages) {
    const role = msg._getType?.() ?? msg.role ?? 'user';
    const content = typeof msg.content === 'string'
      ? msg.content
      : Array.isArray(msg.content)
        ? msg.content.map(b => typeof b === 'string' ? b : JSON.stringify(b)).join('\n')
        : String(msg.content ?? '');

    if (role === 'system') {
      parts.push(`[SYSTEM]\n${content}`);
    } else if (role === 'tool') {
      parts.push(`[TOOL RESULT: ${msg.name ?? 'tool'}]\n${content}`);
    } else if (role === 'ai' || role === 'assistant') {
      parts.push(`[ASSISTANT]\n${content}`);
    } else {
      parts.push(`[USER]\n${content}`);
    }
  }
  return parts.join('\n\n');
}

/**
 * Serialize bound tool schemas into a system-prompt appendix so the model
 * knows what tools are available and how to call them.
 */
function toolsToSystemAppendix(tools) {
  if (!tools || tools.length === 0) return '';
  const schemas = tools.map(t => {
    const name = t.name ?? t.lc_kwargs?.name ?? 'unknown';
    const desc = t.description ?? t.lc_kwargs?.description ?? '';
    const schema = t.schema ?? t.lc_kwargs?.schema;
    let schemaStr = '';
    if (schema) {
      try {
        // Handle zod schemas by converting to JSON schema shape
        if (typeof schema.toJSONSchema === 'function') {
          schemaStr = JSON.stringify(schema.toJSONSchema(), null, 2);
        } else if (typeof schema === 'object') {
          schemaStr = JSON.stringify(schema, null, 2);
        }
      } catch { /* ignore serialization errors */ }
    }
    return `- ${name}: ${desc}${schemaStr ? '\n  Schema: ' + schemaStr : ''}`;
  });
  return `\n\nAVAILABLE TOOLS:\n${schemas.join('\n')}\n\nTo call a tool, respond with a JSON block:\n\`\`\`tool_call\n{"name": "<tool_name>", "arguments": {...}}\n\`\`\``;
}

/**
 * Parse pi-bolt text output for tool calls embedded as ```tool_call blocks.
 * Returns { content, toolCalls }.
 */
function parseResponse(rawOutput) {
  const toolCalls = [];
  let content = rawOutput;

  // Match ```tool_call ... ``` blocks
  const toolCallRegex = /```tool_call\s*\n?([\s\S]*?)```/g;
  let match;
  while ((match = toolCallRegex.exec(rawOutput)) !== null) {
    try {
      const parsed = JSON.parse(match[1].trim());
      toolCalls.push({
        name: parsed.name ?? parsed.tool ?? 'unknown',
        args: parsed.arguments ?? parsed.args ?? {},
        id: parsed.id ?? `call_${randomUUID().slice(0, 8)}`,
      });
    } catch {
      // Malformed tool call block — leave in content
    }
  }

  // Strip matched tool_call blocks from visible content
  if (toolCalls.length > 0) {
    content = rawOutput.replace(toolCallRegex, '').trim();
  }

  return { content, toolCalls };
}

export class PiBackedChatModel {
  /**
   * @param {string} modelId — e.g. "anthropic/claude-sonnet-4" or "ghostcli/claude-opus-5-5"
   * @param {object[]} [tools] — pre-bound tool schemas
   * @param {string} [reasoningEffort] — pi-bolt --thinking level: off, minimal, low, medium, high, xhigh, max
   */
  constructor(modelId, tools = [], reasoningEffort) {
    this.modelId = modelId;
    this.tools = tools;
    this.reasoningEffort = reasoningEffort;
    // LangChain compatibility markers
    this.lc_namespace = ['langchain', 'chat_models', 'pi'];
    this.lc_serializable = false;
  }

  /**
   * Return a new instance with the given tools bound. Leafi calls this before
   * invoke() when a node has tool_use configured.
   */
  bindTools(tools) {
    return new PiBackedChatModel(this.modelId, [...this.tools, ...tools], this.reasoningEffort);
  }

  /**
   * Run inference via pi-bolt --print. Respects AbortSignal.
   * Returns an AIMessageChunk-shaped object that Leafi can read.
   */
  async invoke(messages, options = {}) {
    const signal = options.signal;
    const prompt = messagesToPrompt(messages);
    const systemAppendix = toolsToSystemAppendix(this.tools);
    const fullPrompt = systemAppendix ? `${prompt}\n\n${systemAppendix}` : prompt;

    let stdout;

    if (TEST_TRANSPORT === 'deterministic') {
      // Use in-process deterministic transport — no subprocess, no network, no tokens
      try {
        const result = await deterministicInvoke(fullPrompt, signal);
        stdout = result.stdout;
      } catch (err) {
        throw new Error(`Deterministic transport failed: ${err.message}`);
      }
    } else {
      // Original path: spawn pi-bolt --print subprocess
      const args = [
        '--print',
        '--model', this.modelId,
        '--no-session',
        '--no-tools',           // We handle tools via prompt, not pi-bolt builtins
        '--no-context-files',   // Don't load AGENTS.md etc. into inference context
      ];
      // Wire reasoning effort to pi-bolt --thinking flag (discovered: pi-bolt --help)
      if (this.reasoningEffort) {
        args.push('--thinking', this.reasoningEffort);
      }
      args.push('-p', fullPrompt);

      stdout = await new Promise((resolve, reject) => {
        const child = execFile(PI_BOLT, args, {
          timeout: 120_000,
          maxBuffer: 10 * 1024 * 1024,
          env: { ...process.env },
        }, (error, out, stderr) => {
          if (signal?.aborted) {
            reject(new Error('Aborted'));
            return;
          }
          if (error) {
            reject(new Error(`pi-bolt failed: ${error.message}\nstderr: ${stderr}`));
            return;
          }
          resolve(out);
        });

        if (signal) {
          signal.addEventListener('abort', () => {
            child.kill('SIGTERM');
          }, { once: true });
        }
      });
    }

    // Parse response identically regardless of transport source
    try {
      const { content, toolCalls } = parseResponse(stdout);
      return {
        content,
        tool_calls: toolCalls,
        additional_kwargs: {
          reasoning_content: '',
        },
        usage_metadata: {
          input_tokens: 0,
          output_tokens: 0,
          total_tokens: 0,
          input_token_details: { cache_read: 0, cache_creation: 0 },
          output_token_details: { reasoning: 0 },
        },
        _getType: () => 'ai',
        role: 'ai',
      };
    } catch (parseErr) {
      throw new Error(`Failed to parse response: ${parseErr.message}`);
    }
  }
}