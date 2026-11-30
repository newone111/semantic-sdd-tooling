/**
 * DeterministicTestTransport — zero-consumption inference boundary substitute.
 *
 * Returns fixture responses based on prompt content. Never makes network calls,
 * spawns subprocesses, or consumes provider tokens. Used exclusively for
 * Z01–Z18 acceptance verification under the zero-consumption mandate.
 */

const TOOL_CALL_FIXTURE = `\`\`\`tool_call
{"name": "read_file", "arguments": {"path": "src/app.ts"}, "id": "call_fixture_001"}
\`\`\`

I'll read that file to analyze the impact.`;

const STRUCTURED_FIXTURE = `{
  "verdict": "PASS",
  "findings": ["No breaking changes detected"],
  "affected_files": ["src/app.ts", "src/routes.ts"]
}`;

const DEFAULT_FIXTURE = "This is a deterministic test response. No provider tokens were consumed.";

/**
 * Simulate inference with deterministic output. Respects AbortSignal.
 * @param {string} prompt - The full prompt text
 * @param {AbortSignal} [signal] - Optional abort signal
 * @returns {Promise<{stdout: string}>}
 */
export async function deterministicInvoke(prompt, signal) {
  // Simulate minimal async delay (real parsing takes time)
  await new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, 5);
    if (signal) {
      signal.addEventListener('abort', () => {
        clearTimeout(timer);
        reject(new Error('Aborted'));
      }, { once: true });
    }
  });

  if (signal?.aborted) {
    throw new Error('Aborted');
  }

  let stdout;
  const lowerPrompt = prompt.toLowerCase();

  if (lowerPrompt.includes('available tools') && lowerPrompt.includes('read_file')) {
    stdout = TOOL_CALL_FIXTURE;
  } else if (lowerPrompt.includes('structured') || lowerPrompt.includes('json') || lowerPrompt.includes('verdict')) {
    stdout = STRUCTURED_FIXTURE;
  } else if (lowerPrompt.includes('error') || lowerPrompt.includes('fail')) {
    throw new Error('Simulated provider error: rate_limit_exceeded');
  } else {
    stdout = DEFAULT_FIXTURE;
  }

  return { stdout };
}