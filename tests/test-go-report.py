"""Validate the single log frame, without reopening a replay report pathname."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys
import unittest

BEGIN = "H0_GO_REPLAY_REPORT_BEGIN"
END = "H0_GO_REPLAY_REPORT_END"
FILES = {"main.go", "stage_windows.go", "stage_other.go", "stage_windows_test.go", "go.mod", "go.sum", "replay.ps1", "README.md"}

def parse_frame(text):
    lines = text.splitlines()
    if lines.count(BEGIN) != 1 or lines.count(END) != 1:
        raise ValueError("Expected exactly one report frame")
    start, end = lines.index(BEGIN), lines.index(END)
    if end != start + 2:
        raise ValueError("Invalid report framing")
    frame = json.loads(lines[start + 1])
    if frame["schema"] != "h0-go-sdk-replay-v1":
        raise ValueError("Unknown report schema")
    payload = base64.b64decode(frame["result_utf8_base64"], validate=True)
    if hashlib.sha256(payload).hexdigest() != frame["result_sha256"]:
        raise ValueError("Report checksum mismatch")
    return frame, json.loads(payload)

def validate(text, source, revision):
    frame, result = parse_frame(text)
    if frame["source_revision"] != revision or set(frame["source_sha256"]) != FILES:
        raise ValueError("Source provenance mismatch")
    for name, digest in frame["source_sha256"].items():
        if hashlib.sha256((source / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Source hash mismatch: " + name)
    if not result["passed"] or len(result["comparisons"]) != 24 or result["ping_checks"] != 12 or len(result["sessions"]) != 2:
        raise ValueError("Report counts mismatch")
    if result["binary_bytes"] != 49152 or result["binary_sha256"] != "444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1":
        raise ValueError("Released image mismatch")
    identity = result["build_identity"]
    sdk_sum = next(line.split()[2] for line in (source / "go.sum").read_text().splitlines() if line.startswith("github.com/modelcontextprotocol/go-sdk v1.2.0 "))
    if identity["go_version"] != "go1.27.4" or identity["main_module"] != "h0lang.com/localagi-mcp-trial" or identity["sdk_path"] != "github.com/modelcontextprotocol/go-sdk" or identity["sdk_version"] != "v1.2.0" or identity["sdk_sum"] != sdk_sum:
        raise ValueError("Running client SDK/toolchain provenance mismatch")
    if identity["settings"] != {"-compiler":"gc", "CGO_ENABLED":"0", "GOOS":"windows", "GOARCH":"amd64", "GOAMD64":"v1"}:
        raise ValueError("Running client build target mismatch")
    cases = ["", "H0 native", "line1\nline2\r\tend", '한글 😀 "quoted" \\ path', "zero\0byte", "H0" * 2048]
    for n, row in enumerate(result["comparisons"]):
        value = cases[(n % 12) // 2]
        raw = value.encode("utf-8")
        expected = hashlib.sha256(raw).hexdigest() if n % 2 else base64.b64encode(raw).decode()
        if row != {"session": n // 12 + 1, "tool": "h0_sha256" if n % 2 else "h0_base64", "input": value, "input_utf8_bytes": len(raw), "expected": expected, "actual": expected}:
            raise ValueError("Independent reference mismatch")
    if not all(s["native_exited"] and s["native_exit_code"] == 0 for s in result["sessions"]):
        raise ValueError("Unsuccessful native exit")
    return result

class FramingTests(unittest.TestCase):
    def setUp(self):
        payload = b'{"passed":true}'
        frame = {"schema":"h0-go-sdk-replay-v1", "result_utf8_base64":base64.b64encode(payload).decode(), "result_sha256":hashlib.sha256(payload).hexdigest()}
        self.valid = BEGIN + "\n" + json.dumps(frame) + "\n" + END
    def test_single_frame(self):
        self.assertTrue(parse_frame("diagnostic\n" + self.valid + "\nfinished")[1]["passed"])
    def test_duplicate_frame_rejected(self):
        with self.assertRaises(ValueError): parse_frame(self.valid + "\n" + self.valid)
    def test_missing_frame_rejected(self):
        for text in ("", self.valid.replace(END, ""), self.valid.replace(BEGIN, "")):
            with self.assertRaises(ValueError): parse_frame(text)
    def test_malformed_framing_rejected(self):
        for text in (self.valid.replace("\n", "\nextra\n", 1), END + "\n" + self.valid.replace(END, "")):
            with self.assertRaises(ValueError): parse_frame(text)
    def test_payload_substitution_rejected(self):
        with self.assertRaises(ValueError): parse_frame(self.valid.replace("eyJwYXNzZWQiOnRydWV9", "e30="))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    if args.self_test:
        unittest.main(argv=[sys.argv[0]])
    else:
        validate(sys.stdin.read(), args.source, args.revision)
        print("Framed Go report validated: source revision/hashes, 24 references, 12 pings, 2 successful exits")
