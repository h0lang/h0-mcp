"""Validate defined workloads before emitting any benchmark result; standard library only."""
import argparse
import ast
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PERFORMANCE_MARKER = "H0_MCP_BENCHMARK_JSON "
CORRECTNESS_MARKER = "H0_MCP_BENCHMARK_CORRECTNESS_JSON "

class BenchmarkError(Exception):
    pass

def need(condition, message):
    if not condition: raise BenchmarkError(message)

def sha(raw): return hashlib.sha256(raw).hexdigest()

def strict_json(raw):
    if isinstance(raw, bytes): raw = raw.decode("utf-8", errors="strict")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            need(key not in result, "Duplicate response field")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))

def oracle_merkle(source):
    # Independent batch formulation; does not import either streaming reference.
    lines = [line.strip(b" \t\r") for line in source.encode("utf-8").split(b"\n")]
    code = [line for line in lines if line and line[:1] not in (b"#", b">")]
    leaves = b"".join(hashlib.sha256(b"H0SEC\0" + line).digest() for line in code)
    return "root " + hashlib.sha256(b"H0ROOT\0" + leaves).hexdigest() + " sections=" + str(len(code))

def oracle_cabi(fields):
    widths = [int(part.strip(" \t\r\n")) for part in fields.split(",")]
    offsets, end = [], 0
    for width in widths:
        end = ((end + width - 1) // width) * width
        offsets.append(end)
        end += width
    size = ((end + max(widths) - 1) // max(widths)) * max(widths)
    return "size=" + str(size) + " offsets=[" + ",".join(map(str, offsets)) + "]"

def text_result(value): return {"content": [{"type": "text", "text": value}]}
def response(identifier, result): return {"jsonrpc": "2.0", "id": identifier, "result": result}
def error(identifier, message): return {"jsonrpc": "2.0", "id": identifier, "error": {"code": -32602, "message": message}}
def call(identifier, name, arguments): return {"jsonrpc": "2.0", "id": identifier, "method": "tools/call", "params": {"name": name, "arguments": arguments}}

def encoded(messages):
    frames = [json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8") for message in messages]
    need(all(len(frame) <= 65536 for frame in frames), "Fixture exceeds per-line frame bound")
    return b"\n".join(frames) + b"\n"

def fixtures(contract, source):
    for vector in contract["known_answers"]["Merkle"]:
        need(oracle_merkle(vector["source"]) == vector["result"], "Independent Merkle KAT failed")
    for vector in contract["known_answers"]["CABI"]:
        need(oracle_cabi(vector["fields"]) == vector["result"], "Independent C ABI KAT failed")
    cold = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "bench", "version": "1.0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
            call(4, "h0_sha256", {"input": "H0"}), call(5, "h0_base64", {"input": "H0!"}),
            call(6, "h0_merkle_root", {"source": source}), call(7, "h0_cabi_layout", {"fields": "1,4,8,8"}),
            {"jsonrpc": "2.0", "id": 8, "method": "no_such_method"}]
    expected = [response(1, contract["initialize_result"]), response(2, {}), response(3, {"tools": contract["tools"]}),
                response(4, text_result(hashlib.sha256(b"H0").hexdigest())), response(5, text_result(base64.b64encode(b"H0!").decode("ascii"))),
                response(6, text_result(oracle_merkle(source))), response(7, text_result(oracle_cabi("1,4,8,8"))),
                {"jsonrpc": "2.0", "id": 8, "error": {"code": -32601, "message": "Method not found"}}]
    burst = [call(i, "h0_sha256", {"input": f"payload-{i:04d}-benchmark-string"}) for i in range(1, 501)]
    burst_expected = [response(i, text_result(hashlib.sha256(f"payload-{i:04d}-benchmark-string".encode()).hexdigest())) for i in range(1, 501)]
    checks, answers = [], []
    def positive(name, args, result):
        identifier = 1000 + len(checks)
        checks.append(call(identifier, name, args)); answers.append(response(identifier, text_result(result)))
    def negative(name, args, message):
        identifier = 1000 + len(checks)
        checks.append(call(identifier, name, args)); answers.append(error(identifier, message))
    for value in ["", "H0!", "한글🙂", "line1\nline2\n"]:
        positive("h0_sha256", {"input": value}, hashlib.sha256(value.encode()).hexdigest())
        positive("h0_base64", {"input": value}, base64.b64encode(value.encode()).decode("ascii"))
        positive("h0_base64_decode", {"input": base64.b64encode(value.encode()).decode("ascii")}, value)
    for vector in contract["known_answers"]["Merkle"]:
        positive("h0_merkle_root", {"source": vector["source"]}, vector["result"])
    positive("h0_merkle_root", {"source": source}, oracle_merkle(source))
    for vector in contract["known_answers"]["CABI"]:
        positive("h0_cabi_layout", {"fields": vector["fields"]}, vector["result"])
    positive("h0_cabi_layout", {"fields": " 1,\t4,\n8,\r8 "}, oracle_cabi("1,4,8,8"))
    for fields in ["", "16", "1,,4", "1,", "1\v", "1\f", "1 2"]:
        negative("h0_cabi_layout", {"fields": fields}, "Expected widths 1,2,4,8")
    negative("h0_cabi_layout", {"fields": ",".join(["1"] * 65)}, "Too many fields (maximum 64)")
    negative("h0_cabi_layout", {"fields": "1" * 257}, "Fields exceeds 256 UTF-8 bytes")
    negative("h0_sha256", {"input": "x" * 32769}, "Input exceeds 32768 UTF-8 bytes")
    negative("h0_base64", {"input": "x" * 16385}, "Input exceeds 16384 UTF-8 bytes")
    negative("h0_base64_decode", {"input": "Zh=="}, "Expected canonical standard Base64")
    negative("h0_base64_decode", {"input": "/w=="}, "Decoded bytes must be valid UTF-8")
    negative("h0_base64_decode", {"input": "A" * 21849}, "Input exceeds 21848 UTF-8 bytes")
    negative("h0_base64_decode", {"input": "A" * 21848}, "Decoded input exceeds 16384 bytes")
    negative("h0_merkle_root", {"source": "x" * 32769}, "Source exceeds 32768 UTF-8 bytes")
    negative("h0_sha256", {"input": 0}, "Expected input string")
    return {"cold": (encoded(cold), expected, 9), "burst": (encoded(burst), burst_expected, 500),
            "preflight": (encoded(checks), answers, len(checks))}

def same_json_type_and_value(actual, expected):
    # Python numeric equality alone admits True == 1 and 1.0 == 1.
    if type(actual) is not type(expected): return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(same_json_type_and_value(actual[key], value) for key, value in expected.items())
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(same_json_type_and_value(a, e) for a, e in zip(actual, expected))
    return actual == expected

def validate_output(raw, expected):
    need(raw.endswith(b"\n"), "Missing final response LF")
    lines = raw[:-1].split(b"\n")
    need(all(lines) and len(lines) == len(expected), "Missing, extra or blank response")
    try: actual = [strict_json(line) for line in lines]
    except (ValueError, UnicodeDecodeError): raise BenchmarkError("Invalid response JSON") from None
    for index, (observed, wanted) in enumerate(zip(actual, expected)):
        need(same_json_type_and_value(observed, wanted), "Response index " + str(index) + ": JSON type, content, ID or envelope differs")
    return {"responses": len(actual), "stdout_bytes": len(raw), "stdout_sha256": sha(raw)}

def parse_measurement(raw):
    lines = raw.splitlines()
    need(len(lines) == 1 and lines[0].startswith(b"H0_WAIT4_SAMPLE\t"), "Measurement failed or target wrote stderr")
    metrics = strict_json(lines[0].split(b"\t", 1)[1])
    need(set(metrics) == {"wall_ns", "peak_rss_KiB", "exit_code"}, "Invalid measurement fields")
    need(all(type(metrics[key]) is int for key in metrics), "Invalid measurement types")
    need(metrics["exit_code"] == 0 and metrics["wall_ns"] > 0 and metrics["peak_rss_KiB"] >= 0, "Invalid wait4 sample")
    # Preserve the raw kernel value. Zero is unavailable, not zero memory or a fallback.
    metrics["peak_rss_available"] = metrics["peak_rss_KiB"] > 0
    return metrics

def summarize_rss(samples):
    need(bool(samples), "Missing measured RSS samples")
    values = [item["peak_rss_KiB"] for item in samples]
    need(all(type(value) is int and value >= 0 for value in values), "Invalid raw RSS value")
    positive = sum(value > 0 for value in values)
    return {"median_peak_rss_KiB": statistics.median(values) if positive == len(values) else None,
            "RSS_positive_samples": positive, "RSS_unavailable_samples": len(values) - positive}

def generate_references(directory, contract):
    # Prepare before timing; comparators perform no contract-file I/O at startup.
    value = {key: contract[key] for key in ["initialize_result", "tools", "decoded_UTF8_caps"]}
    generated = {}
    for name, literal in [("reference.py", repr(value)), ("reference.cjs", json.dumps(value, ensure_ascii=True, separators=(",", ":")))]:
        template = (HERE / name).read_text(encoding="utf-8")
        need(template.count("__H0_BENCH_CONTRACT__") == 1, "Reference template changed")
        source = template.replace("__H0_BENCH_CONTRACT__", literal)
        if name.endswith(".py"): ast.parse(source)
        file = directory / name
        file.write_text(source, encoding="utf-8", newline="\n")
        generated[name] = {"file": file, "sha256": sha(file.read_bytes()), "bytes": file.stat().st_size}
    return generated

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    parser.add_argument("--verify-only", action="store_true", help="Correctness only; no C compilation or timing")
    args = parser.parse_args()
    need(sys.version_info >= (3, 10), "Python3.10+ is required")
    need(args.verify_only or (sys.platform.startswith("linux") and platform.machine() == "x86_64"), "Measurement requires Linux x86_64 wait4 units")
    binary = Path(args.binary).resolve()
    native = binary.read_bytes()
    if not args.verify_only: need(native[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<H", native, 18)[0] == 62, "Measurement requires Linux amd64 ELF")
    node = shutil.which("node"); gcc = shutil.which("gcc")
    need(node is not None, "Node is required; comparators cannot be silently omitted")
    need(args.verify_only or gcc is not None, "gcc is required; no zero-RSS timing fallback")
    contract_raw = (HERE / "contract.json").read_bytes(); contract = json.loads(contract_raw)
    source_raw = (HERE.parent / "src/h0-mcp.h0").read_bytes()
    need(len(source_raw) < 32768, "Actual project source must fit the Merkle workload")
    source = source_raw.decode("utf-8"); cases = fixtures(contract, source)
    # Do not inherit provider credentials, dotenv hooks, preload hooks or NODE_OPTIONS.
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR") if key in os.environ}
    env.update(LC_ALL="C", PYTHONDONTWRITEBYTECODE="1")
    def version(command):
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, check=True)
        return result.stdout.decode("utf-8").splitlines()[0]
    node_version = version([node, "--version"])
    need(re.fullmatch(r"v\d+\.\d+\.\d+", node_version) and int(node_version[1:].split(".")[0]) >= 18, "Node18+ is required")
    with tempfile.TemporaryDirectory(prefix="h0-mcp-bench-") as work:
        directory = Path(work); generated = generate_references(directory, contract)
        targets = [("h0-mcp", [str(binary)]), ("python-stdlib", [sys.executable, "-I", "-B", str(generated["reference.py"]["file"])]),
                   ("node-stdlib", [node, "--no-addons", str(generated["reference.cjs"]["file"])])]
        inputs = {}
        for mode, (payload, expected, messages) in cases.items():
            inputs[mode] = directory / (mode + ".jsonl"); inputs[mode].write_bytes(payload)
        sink = directory / "stdout.bin"  # The same regular-file sink for all targets and modes.
        def safe_diagnostic(raw):
            text = raw.decode("utf-8", "replace")
            for private in [str(directory), str(HERE), str(binary.parent)]:
                text = text.replace(private, "<local-path>")
            return text[:2048]
        def invoke(command, mode, measure=None):
            payload, expected, count = cases[mode]
            with inputs[mode].open("rb") as incoming, sink.open("wb") as outgoing:
                result = subprocess.run(([str(measure)] if measure else []) + command,
                                        stdin=incoming, stdout=outgoing, stderr=subprocess.PIPE, env=env)
            label = next(name for name, argv in targets if argv == command)
            context = label + "/" + mode + ": "
            need(result.returncode == 0, context + "child exit=" + str(result.returncode) + "; stderr=" + safe_diagnostic(result.stderr))
            metrics = None
            if measure:
                metrics = parse_measurement(result.stderr)
            else: need(not result.stderr, "Preflight target wrote stderr")
            # C clock and wait4 have completed. Parsing, hashes and validation are outside timing.
            try: validation = validate_output(sink.read_bytes(), expected)
            except BenchmarkError as error: raise BenchmarkError(context + str(error)) from None
            return metrics, validation
        preflight = {}
        for label, command in targets:
            _, validation = invoke(command, "preflight")
            preflight[label] = validation
        if args.verify_only:
            checked = {}
            for label, command in targets:
                checked[label] = {mode: invoke(command, mode)[1] for mode in ["cold", "burst"]}
            print(CORRECTNESS_MARKER + json.dumps({"passed": True, "preflight": preflight, "workloads": checked,
                  "native_sha256": sha(native), "native_bytes": len(native), "source_fixture_sha256": sha(source_raw),
                  "contract_sha256": sha(contract_raw), "node_version": node_version,
                  "generated_reference_sha256": {name: data["sha256"] for name, data in generated.items()},
                  "scope": "Defined-workload correctness only; no measurement, compilation or performance result."}, separators=(",", ":")))
            return
        measure = directory / "measure"
        built = subprocess.run([gcc, "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror", str(HERE / "measure.c"), "-o", str(measure)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        need(built.returncode == 0, "C measurement compilation failed; no fallback")
        raw_samples, summaries = [], {}
        for mode, runs in [("cold", 11), ("burst", 5)]:
            for label, command in targets:
                measured = []
                for index in range(runs + 1):
                    metrics, validation = invoke(command, mode, measure)
                    sample = {"target": label, "mode": mode, "warmup": index == 0, "sample_index": index,
                              **metrics, **validation}
                    raw_samples.append(sample)
                    if index: measured.append(metrics)
                median_ns = statistics.median(item["wall_ns"] for item in measured)
                summary = {"samples": runs, "median_wall_ns": median_ns, "median_wall_ms": median_ns / 1e6,
                           **summarize_rss(measured)}
                if mode == "burst": summary["calls_per_second"] = 500e9 / median_ns
                summaries.setdefault(mode, {})[label] = summary
        cpu = "unavailable"
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip(); break
        distribution = "unavailable"
        try: distribution = platform.freedesktop_os_release().get("PRETTY_NAME", "unavailable")
        except (OSError, AttributeError): pass
        report = {"schema_version": 1, "passed": True, "mode": "linux-vfork-wait4-child-regular-file-stdout",
                  "scope": "Defined workloads and selected argument controls; not complete equivalent MCP implementations.",
                  "units": {"wall": "nanoseconds", "display_wall": "milliseconds", "ru_maxrss": "KiB on Linux; raw kernel zero means unavailable"},
                  "native": {"bytes": len(native), "sha256": sha(native)},
                  "fixture": {"name": "src/h0-mcp.h0", "bytes": len(source_raw), "sha256": sha(source_raw)},
                  "workloads": {"cold": {"messages": 9, "responses": 8, "tool_calls": 4, "includes_spawn": True, "stdin_bytes": len(cases["cold"][0]), "stdin_sha256": sha(cases["cold"][0])},
                                "burst": {"SHA256_calls": 500, "handshake": False, "includes_spawn": True, "stdin_bytes": len(cases["burst"][0]), "stdin_sha256": sha(cases["burst"][0])}},
                  "preflight": preflight, "warmups_per_target_per_workload": 1,
                  "sampling_order": [mode + ":" + label for mode in ["cold", "burst"] for label, _ in targets],
                  "environment": {"CPU_model": cpu, "logical_CPUs": os.cpu_count(), "OS": platform.system(),
                                  "distribution": distribution, "architecture": platform.machine(), "kernel": platform.release(),
                                  "Python": platform.python_version(), "Node": node_version, "gcc": version([gcc, "--version"])},
                  "source_sha256": {name: sha((HERE / name).read_bytes()) for name in
                                    ["run.sh", "driver.py", "measure.c", "reference.py", "reference.cjs", "contract.json"]},
                  "generated_reference_sha256": {name: data["sha256"] for name, data in generated.items()},
                  "measurement_binary": {"sha256": sha(measure.read_bytes()), "bytes": measure.stat().st_size},
                  "summary": summaries, "raw_samples": raw_samples,
                  "RSS_samples": {"positive": sum(item["peak_rss_available"] for item in raw_samples),
                                  "unavailable": sum(not item["peak_rss_available"] for item in raw_samples),
                                  "includes_warmups": True},
                  "validation_outside_timing": True, "stdout_sink": "same regular file, truncated before every sample",
                  "contract_IO_in_timed_references": False,
                  "limits": ["Kernel RSS zero is preserved as unavailable. A target/workload RSS median is null if any measured sample is unavailable; warmups do not enter that median.",
                             "No separate sample watchdog; existing enclosing CI job bound remains. Cwait4 reaps its direct child.",
                             "No hostnames, full local paths or credential/environment dump included.",
                             "No model, token-saving, complete MCP-conformance or general reliability claim."]}
        # This is the first performance output; any earlier failed sample raises before it.
        print(PERFORMANCE_MARKER + json.dumps(report, separators=(",", ":")))

if __name__ == "__main__":
    try: main()
    except Exception as error:
        detail = str(error) if isinstance(error, BenchmarkError) else type(error).__name__
        print("Benchmark aborted; no performance result emitted: " + detail, file=sys.stderr)
        raise SystemExit(1)
