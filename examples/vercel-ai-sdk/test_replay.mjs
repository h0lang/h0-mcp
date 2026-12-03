// Boundary fixtures are captured converted results, not a mocked SDK.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { requireConvertedSuccess } from './converted-result.mjs';
const report = JSON.parse(await readFile(process.argv[2], 'utf8'));
const rows = report.sessions.flatMap(session => session.comparisons);
assert.equal(rows.length, 48);
let oldAccepted = 0, rejected = 0;
for (const row of rows) {
  requireConvertedSuccess(row.actual, row.expected);
  for (const value of [undefined, 'false', 0, null, true]) {
    const actual = structuredClone(row.actual);
    if (value === undefined) delete actual.isError; else actual.isError = value;
    const old = actual?.isError !== true && JSON.stringify(actual?.content) === JSON.stringify([{ type: 'text', text: row.expected }]);
    if (value !== true) { assert.equal(old, true); oldAccepted++; }
    assert.throws(() => requireConvertedSuccess(actual, row.expected), /Converted tool returned an incorrect result/);
    rejected++;
  }
  const altered = structuredClone(row.actual); altered.content = [{ type: 'text', text: 'owned wrong content' }];
  assert.throws(() => requireConvertedSuccess(altered, row.expected), /Converted tool returned an incorrect result/);
}
console.log(JSON.stringify({ passed: true, real_baseline_results: rows.length, old_invalid_flags_accepted: oldAccepted, invalid_flags_rejected: rejected, altered_contents_rejected: rows.length, SDK_or_native_processes_started: 0 }));
