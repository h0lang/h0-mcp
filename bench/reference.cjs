// Node built-ins only; defined benchmark contract, not complete MCP conformance.
'use strict';
const crypto = require('node:crypto');
const readline = require('node:readline');
const contract = __H0_BENCH_CONTRACT__;
const caps = contract.decoded_UTF8_caps;
class ArgumentError extends Error {}
function argument(args, key, name) {
  if (!args || typeof args !== 'object' || Array.isArray(args) || !Object.hasOwn(args, key)) throw new ArgumentError('Missing ' + key);
  if (typeof args[key] !== 'string') throw new ArgumentError('Expected ' + key + ' string');
  const raw = Buffer.from(args[key], 'utf8');
  if (raw.length > caps[name]) {
    const label = {input: 'Input', source: 'Source', fields: 'Fields'}[key];
    throw new ArgumentError(`${label} exceeds ${caps[name]} UTF-8 bytes`);
  }
  return raw;
}
function merkle(raw) {
  const root = crypto.createHash('sha256').update(Buffer.from('H0ROOT\0'));
  let start = 0, count = 0;
  for (let end = 0; end <= raw.length; end++) {
    if (end !== raw.length && raw[end] !== 10) continue;
    let left = start, right = end;
    while (left < right && [32, 9, 13].includes(raw[left])) left++;
    while (right > left && [32, 9, 13].includes(raw[right - 1])) right--;
    const line = raw.subarray(left, right);
    if (line.length && line[0] !== 35 && line[0] !== 62) {
      root.update(crypto.createHash('sha256').update(Buffer.from('H0SEC\0')).update(line).digest());
      count++;
    }
    start = end + 1;
  }
  return `root ${root.digest('hex')} sections=${count}`;
}
function cabi(raw) {
  const tokens = raw.toString('utf8').split(',').map(t => t.replace(/^[ \t\r\n]+|[ \t\r\n]+$/g, ''));
  if (tokens.some(t => !['1', '2', '4', '8'].includes(t))) throw new ArgumentError('Expected widths 1,2,4,8');
  if (tokens.length > 64) throw new ArgumentError('Too many fields (maximum 64)');
  let offset = 0, alignment = 1;
  const offsets = [];
  for (const token of tokens) {
    const width = Number(token);
    alignment = Math.max(alignment, width);
    offset = Math.ceil(offset / width) * width;
    offsets.push(offset);
    offset += width;
  }
  return `size=${Math.ceil(offset / alignment) * alignment} offsets=[${offsets.join(',')}]`;
}
function decodeBase64(raw) {
  const decoded = Buffer.from(raw.toString('ascii'), 'base64');
  if (!Buffer.from(decoded.toString('base64'), 'ascii').equals(raw)) throw new ArgumentError('Expected canonical standard Base64');
  if (decoded.length > 16384) throw new ArgumentError('Decoded input exceeds 16384 bytes');
  const text = decoded.toString('utf8');
  if (!Buffer.from(text, 'utf8').equals(decoded)) throw new ArgumentError('Decoded bytes must be valid UTF-8');
  return text;
}
function call(params) {
  if (!params || typeof params !== 'object' || Array.isArray(params)) throw new ArgumentError('Missing params');
  if (!Object.hasOwn(params, 'name')) throw new ArgumentError('Missing tool name');
  if (typeof params.name !== 'string') throw new ArgumentError('Invalid tool name');
  const name = params.name;
  if (!Object.hasOwn(caps, name)) throw new ArgumentError('Unknown tool');
  const key = name === 'h0_merkle_root' ? 'source' : name === 'h0_cabi_layout' ? 'fields' : 'input';
  const raw = argument(params.arguments, key, name);
  let text;
  if (name === 'h0_sha256') text = crypto.createHash('sha256').update(raw).digest('hex');
  else if (name === 'h0_base64') text = raw.toString('base64');
  else if (name === 'h0_base64_decode') text = decodeBase64(raw);
  else if (name === 'h0_merkle_root') text = merkle(raw);
  else text = cabi(raw);
  return {content: [{type: 'text', text}]};
}
function emit(value) { process.stdout.write(JSON.stringify(value) + '\n'); }
readline.createInterface({input: process.stdin, crlfDelay: Infinity}).on('line', line => {
  if (!line) return;
  if (Buffer.byteLength(line, 'utf8') > 65536) return emit({jsonrpc: '2.0', id: null, error: {code: -32600, message: 'Invalid Request'}});
  let req;
  try { req = JSON.parse(line); } catch { return emit({jsonrpc: '2.0', id: null, error: {code: -32700, message: 'Parse error'}}); }
  if (!req || typeof req !== 'object' || Array.isArray(req) || req.jsonrpc !== '2.0' || typeof req.method !== 'string') {
    return emit({jsonrpc: '2.0', id: req && Object.hasOwn(req, 'id') ? req.id : null, error: {code: -32600, message: 'Invalid Request'}});
  }
  if (!Object.hasOwn(req, 'id')) return;
  const reply = {jsonrpc: '2.0', id: req.id};
  try {
    if (req.method === 'initialize') reply.result = contract.initialize_result;
    else if (req.method === 'ping') reply.result = {};
    else if (req.method === 'tools/list') reply.result = {tools: contract.tools};
    else if (req.method === 'tools/call') reply.result = call(req.params);
    else reply.error = {code: -32601, message: 'Method not found'};
  } catch (error) {
    if (!(error instanceof ArgumentError)) throw error;
    reply.error = {code: -32602, message: error.message};
  }
  emit(reply);
});
