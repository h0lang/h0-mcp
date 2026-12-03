// Boundary check used by the real replay and fixtures from real SDK output.
export function requireConvertedSuccess(actual, expected) {
  if (actual?.isError !== false || JSON.stringify(actual?.content) !== JSON.stringify([{ type: 'text', text: expected }])) {
    throw new Error('Converted tool returned an incorrect result');
  }
}
