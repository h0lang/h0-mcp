import { createMCPClient } from '@ai-sdk/mcp';
import { StdioMCPTransport } from '@ai-sdk/mcp/mcp-stdio';
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

function requireValue(ok, message) {
  if (!ok) throw new Error(message);
}
const [binaryArgument, resultArgument] = process.argv.slice(2);
requireValue(binaryArgument && resultArgument && process.argv.length === 4, 'Usage: node replay.mjs NATIVE_EXE NEW_RESULTS_JSON');
const binary = resolve(binaryArgument);
const output = resolve(resultArgument);
requireValue(process.platform === 'win32' && process.arch === 'x64', 'This replay requires Windows x64');
const image = await readFile(binary);
const digest = createHash('sha256').update(image).digest('hex');
requireValue(image.length === 49152 && digest === '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1', 'Use the exact released H0 native executable');
const sdk = JSON.parse(await readFile(new URL('./node_modules/@ai-sdk/mcp/package.json', import.meta.url), 'utf8'));
requireValue(sdk.version === '2.0.109', 'Unexpected SDK version');
const cases = ['', 'H0 native', 'line1\nline2\r\tend', '한글 😀 "quoted" \\ path', 'zero\0byte', 'H0'.repeat(2048)];
const expectedTools = ['h0_base64', 'h0_cabi_layout', 'h0_merkle_root', 'h0_sha256'];
const report = { passed: false, sdk: sdk.version, node: process.version, platform: process.platform, architecture: process.arch, native_bytes: image.length, native_sha256: digest, model_calls: 0, sessions: [], scope: 'Actual AI SDK MCP client and converted-tool execution over local stdio. No model, full MCP conformance, performance, external adoption or OS child exit/reaping claim. SDK close completion is checked.' };

for (const discovery of [true, false]) {
  for (const number of [1, 2]) {
    const underlying = new StdioMCPTransport({ command: binary, args: [], shell: false });
    const session = { protocol_version_discovery: discovery, number, traffic: [], comparisons: [], sdk_close_completed: false };
    // Observe the documented transport interface without changing SDK code.
    const transport = {
      supportsProtocolVersionDiscovery: underlying.supportsProtocolVersionDiscovery,
      async start() {
        underlying.onmessage = message => { session.traffic.push({ direction: 'received', message }); transport.onmessage?.(message); };
        underlying.onerror = error => transport.onerror?.(error);
        underlying.onclose = () => transport.onclose?.();
        await underlying.start();
      },
      async send(message, options) {
        session.traffic.push({ direction: 'sent', message });
        await underlying.send(message, options);
      },
      async close() { await underlying.close(); },
    };
    let client;
    try {
      client = await createMCPClient({ transport, protocolVersionDiscovery: discovery, initializationOptions: { signal: AbortSignal.timeout(15000) }, maxRetries: 0 });
      session.initialize_result = client.initializeResult;
      requireValue(client.initializeResult.protocolVersion === '2024-11-05', 'Unexpected negotiated protocol');
      const tools = await client.tools();
      session.tool_names = Object.keys(tools).sort();
      requireValue(JSON.stringify(session.tool_names) === JSON.stringify(expectedTools), 'Unexpected tool discovery');
      for (const input of cases) {
        const data = Buffer.from(input, 'utf8');
        for (const name of ['h0_base64', 'h0_sha256']) {
          const expected = name === 'h0_base64' ? data.toString('base64') : createHash('sha256').update(data).digest('hex');
          const actual = await tools[name].execute({ input }, { messages: [], toolCallId: `h0-${discovery}-${number}-${session.comparisons.length}`, abortSignal: AbortSignal.timeout(15000) });
          requireValue(actual?.isError !== true && JSON.stringify(actual?.content) === JSON.stringify([{ type: 'text', text: expected }]), 'Converted tool returned an incorrect result');
          session.comparisons.push({ tool: name, input, input_utf8_bytes: data.length, expected, actual });
        }
      }
      const sent = session.traffic.filter(row => row.direction === 'sent').map(row => row.message.method);
      requireValue(sent[0] === (discovery ? 'server/discover' : 'initialize'), 'Requested initialization mode was not exercised');
      requireValue(sent.includes('initialize') && sent.includes('notifications/initialized'), 'Legacy initialization incomplete');
    } finally {
      if (client) await client.close();
      else await underlying.close();
      session.sdk_close_completed = true;
    }
    report.sessions.push(session);
  }
}
report.reference_comparisons = report.sessions.reduce((total, session) => total + session.comparisons.length, 0);
requireValue(report.reference_comparisons === 48 && report.sessions.length === 4, 'Incomplete replay');
report.passed = true;
await writeFile(output, JSON.stringify(report, null, 2) + '\n', { encoding: 'utf8', flag: 'wx' });
console.log(JSON.stringify({ passed: true, sdk: report.sdk, reference_comparisons: report.reference_comparisons, sessions: report.sessions.length, model_calls: 0 }));
