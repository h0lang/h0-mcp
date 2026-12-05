"""Private source-only fixture: original Langroid generated ToolMessages, no model."""
import argparse
import asyncio
import datetime
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys
import time

NATIVE_SHA = "585a698f68b514ef48f593a48406628b33d12ee1d77c076b8edf88e42cde4a28"
SOURCE_COMMIT = "e990ef1ca2af08411143c134047a2bf301117420"


def need(value, message):
    if not value:
        raise RuntimeError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def d_path(value):
    path = Path(value)
    need(path.is_absolute(), "Paths must be absolute Windows paths")
    return path


def save_exclusive(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())


def record_line(handle, value):
    handle.write(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n")
    handle.flush()
    os.fsync(handle.fileno())


def semantic_equal(actual, expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(semantic_equal(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(semantic_equal(a, b) for a, b in zip(actual, expected))
    return actual == expected


def model_projection(model, argument_fields):
    fields = model.model_fields
    return {
        "class_name": model.__name__,
        "field_names": sorted(fields),
        "required_fields": sorted(name for name, field in fields.items() if field.is_required()),
        "request_default": fields["request"].default,
        "purpose_default": fields["purpose"].default,
        "id_default": fields["id"].default,
        "argument_fields": {
            name: {"annotation": fields[name].annotation.__name__, "required": fields[name].is_required(),
                   "description": fields[name].description}
            for name in argument_fields
        },
        "original_mcp_tool_name": getattr(model, "_mcp_tool_name"),
        "renamed_fields": getattr(model, "_renamed_fields"),
    }


async def exercise(native, fixtures, expected, source, work, result):
    # Imports are deliberately after all standard-library pre-import gates in main.
    from fastmcp.client.transports import StdioTransport
    from langroid.agent.tools.mcp.fastmcp_client import FastMCPClient, McpError
    from pydantic import ValidationError
    import langroid
    import langroid.agent.tools.mcp.fastmcp_client as original_module
    import langroid.agent.tool_message as original_tool_message

    loaded = {"langroid/__init__.py": Path(langroid.__file__),
              "langroid/agent/tools/mcp/fastmcp_client.py": Path(original_module.__file__),
              "langroid/agent/tool_message.py": Path(original_tool_message.__file__)}
    actual_source_hashes = {name: sha(path.read_bytes()) for name, path in loaded.items()}
    result["loaded_source_sha256"] = actual_source_hashes
    need(actual_source_hashes == expected["langroid_source_files"], "Installed Langroid source differs")
    # Do not set env, clone a transport, monkeypatch settings, construct ChatAgent, or call a provider.
    transport = StdioTransport(command=str(native), args=[], keep_alive=False)
    client = FastMCPClient(transport, persist_connection=True,
                          read_timeout_seconds=datetime.timedelta(seconds=5))
    entered = False
    exact_results = native_errors = recoveries = 0
    try:
        await client.__aenter__()
        entered = True
        original_inner = client.client
        need(original_inner is not None, "Langroid inner client missing")
        original_session = original_inner.session
        result["connected"] = True
        result["plain_transport_keep_alive"] = False
        initialized = original_inner.initialize_result
        need(initialized is not None, "Initialize result missing")
        initialize = initialized.model_dump(mode="json", by_alias=True, exclude_none=True, exclude_unset=True)
        result["initialize"] = initialize
        save_exclusive(work / "initialize.json", initialize)
        need(initialize.get("serverInfo") == {"name": "h0-mcp", "version": expected["server_version"]}, "Initialized server identity differs")
        generated = await client.get_tools_async()
        models = {getattr(model, "_mcp_tool_name"): model for model in generated}
        need(len(generated) == len(models) == 4 and set(models) == {tool["name"] for tool in expected["tools"]}, "Complete discovered tool set differs")
        raw_tools, projections, schemas = [], {}, {}
        for tool in expected["tools"]:
            name = tool["name"]
            native_tool = await client.get_mcp_tool_async(name)
            need(native_tool is not None, "Native tool missing: " + name)
            observed = native_tool.model_dump(mode="json", by_alias=True, exclude_none=True, exclude_unset=True)
            raw_tools.append(observed)
            save_exclusive(work / ("native-tool-" + name + ".json"), observed)
            model = models[name]
            projections[name] = model_projection(model, tool["inputSchema"]["properties"])
            schemas[name] = model.model_json_schema()
        save_exclusive(work / "native-tools.json", raw_tools)
        save_exclusive(work / "ToolMessage-projections.json", projections)
        save_exclusive(work / "ToolMessage-full-schemas.json", schemas)
        need(semantic_equal(raw_tools, expected["tools"]), "Full raw Tool metadata differs")
        need(semantic_equal(projections, expected["ToolMessage_projection"]), "Generated ToolMessage projection differs")
        result["discovered_tool_count"] = len(raw_tools)
        result["full_native_metadata_equal"] = True
        result["explicit_ToolMessage_projection_equal"] = True
        # Required argument controls are local model checks, not extra native calls.
        local_controls = []
        for name, model in models.items():
            try:
                model()
            except ValidationError as error:
                details = error.errors(include_url=False, include_context=False)
                local_controls.append({"tool": name, "rejected": True, "errors": details})
                wanted = expected["ToolMessage_projection"][name]["required_fields"]
                need(sorted(str(item["loc"][0]) for item in details) == wanted and all(item["type"] == "missing" for item in details), "Required-field rejection differs")
            else:
                raise RuntimeError("Missing native argument accepted by generated model")
        save_exclusive(work / "local-required-field-controls.json", local_controls)
        result["local_required_field_rejections"] = len(local_controls)
        with (work / "calls.jsonl").open("x", encoding="utf-8", newline="\n") as records:
            for index, case in enumerate(expected["cases"]):
                need(client.client is original_inner and original_inner.session is original_session, "Connection/session changed before call")
                arguments = {"source": source.decode("utf-8")} if case.get("source_fixture") else case["arguments"]
                record = {"index": index, "label": case["label"], "tool": case["tool"], "arguments": arguments,
                          "result": None, "result_type": None, "error": None, "error_origin": None,
                          "jsonrpc_error_code": None, "jsonrpc_error_message": None}
                started = time.monotonic_ns()
                actual = None
                failure = None
                try:
                    message = models[case["tool"]](**arguments)
                    actual = await message.call_tool_async()
                    record["result"] = actual
                    record["result_type"] = type(actual).__name__
                except Exception as error:
                    failure = error
                    record["error"] = str(error)
                    record["error_class"] = type(error).__name__
                    if isinstance(error, ValidationError):
                        record["error_origin"] = "local_generated_model"
                    elif isinstance(error, McpError):
                        record["error_origin"] = "MCP_protocol_error"
                        record["jsonrpc_error_code"] = error.error.code
                        record["jsonrpc_error_message"] = error.error.message
                    else:
                        record["error_origin"] = "other_client_error"
                record["elapsed_ns"] = time.monotonic_ns() - started
                same = client.client is original_inner and original_inner.session is original_session
                record["same_original_client_and_session"] = same
                # Preserve actual decoded output/error BEFORE assertions. H0 returns text with no attachments.
                record_line(records, record)
                result["calls_recorded"] = index + 1
                need(same, "Original Langroid session changed")
                if "expected_error_code" in case:
                    need(isinstance(failure, McpError) and type(record["jsonrpc_error_code"]) is int and
                         record["jsonrpc_error_code"] == case["expected_error_code"] and
                         record["jsonrpc_error_message"] == case["expected_error_message"], "Exact native RPC error differs")
                    native_errors += 1
                else:
                    need(failure is None and type(actual) is tuple and len(actual) == 2 and
                         type(actual[0]) is str and actual[0] == case["expected"] and
                         type(actual[1]) is list and actual[1] == [], "Exact Langroid converted text/attachments differ")
                    exact_results += 1
                    if "recovery" in case["label"]:
                        recoveries += 1
        result.update(exact_text_results=exact_results, typed_native_errors=native_errors,
                      same_session_recoveries=recoveries)
        need(exact_results == 12 and native_errors == 2 and recoveries == 2 and len(expected["cases"]) == 14, "Final counts differ")
    except BaseException as error:
        result["operation_error"] = {"class": type(error).__name__, "message": str(error)}
        raise
    finally:
        result["close"] = {"entered": entered, "ordinary_close_calls": 0,
                           "direct_native_PID_or_exit_status_observed": False,
                           "scope": "Original Langroid/FastMCP/SDK async close path awaited with keep_alive=False; fields cleared. Transport may suppress disconnect exceptions. No direct PID/exit/reap observation or all-failure-path guarantee."}
        if entered:
            started = time.monotonic_ns()
            result["close"]["ordinary_close_calls"] = 1
            try:
                await client.close()
            except BaseException as error:
                result["close"].update(error_class=type(error).__name__, error=str(error), completed=False)
                raise
            else:
                result["close"].update(error=None, completed=True, client_cleared=client.client is None,
                                       context_cleared=client._cm is None,
                                       underlying_client_connected_after_close=original_inner.is_connected())
            finally:
                result["close"]["elapsed_ns"] = time.monotonic_ns() - started
        else:
            result["close"]["entry_failure_cleanup_observed"] = False


def main():
    need(__debug__, "Normal Python required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--native", required=True)
    parser.add_argument("--fixtures", required=True)
    parser.add_argument("--work", required=True)
    args = parser.parse_args()
    native, fixtures, work = [d_path(value) for value in [args.native, args.fixtures, args.work]]
    need(sys.platform == "win32" and platform.machine().upper() in ("AMD64", "X86_64"), "Windows amd64 trial only")
    need((3, 11) <= sys.version_info[:2] < (3, 14), "Python3.11-3.13 required")
    work.mkdir(exist_ok=False)
    result = {"passed": False, "langroid_version": "0.70.7", "source_commit": SOURCE_COMMIT,
              "component": "Original Langroid FastMCPClient and generated ToolMessage.call_tool_async",
              "model_calls": 0, "ChatAgent_or_full_agent_or_CLI_run": False,
              "raw_native_wire_or_request_ID_observed": False}
    try:
        save_exclusive(work / "intent.json", {"started_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "one_attempt": True})
        need(os.environ.get("PYTHON_DOTENV_DISABLED") == "1", "Parent must disable dotenv before product imports")
        need(os.environ.get("LANGROID_MCP_CONNECT_RETRIES") == "1", "Parent must explicitly request one connect attempt")
        for name in ["TEMP", "TMP", "TMPDIR", "TIKTOKEN_CACHE_DIR"]:
            d_path(os.environ.get(name, ""))
        token_cache = Path(os.environ["TIKTOKEN_CACHE_DIR"]) / "9b5ad71b2ce5302211f9c61530b329a4922fc6a4"
        need(token_cache.is_file() and sha(token_cache.read_bytes()) == "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7", "Verified cl100k_base preseed required before product import")
        fastmcp_env_file = d_path(os.environ.get("FASTMCP_ENV_FILE", ""))
        need(not fastmcp_env_file.exists(), "Parent must supply a known nonexistent FastMCP env file")
        d_path(os.environ.get("FASTMCP_HOME", ""))
        expected_raw = (fixtures / "expected.json").read_bytes()
        expected = json.loads(expected_raw.decode("utf-8"))
        need(expected["langroid_source_commit"] == SOURCE_COMMIT, "Expected source identity differs")
        raw = native.read_bytes()
        need(len(raw) == 53248 and sha(raw) == NATIVE_SHA, "Native016 release identity differs")
        need(expected["native_bytes"] == len(raw) and expected["native_sha256"] == sha(raw), "Expected native identity differs")
        source = (fixtures / "h0-mcp.h0").read_bytes()
        need(len(source) == expected["source_fixture_bytes"] and sha(source) == expected["source_fixture_sha256"], "Source fixture identity differs")
        versions = {name: importlib.metadata.version(name) for name in expected["runtime_versions"]}
        need(versions == expected["runtime_versions"], "Exact planned dependency versions differ")
        result.update(native_bytes=len(raw), native_sha256=sha(raw), expected_sha256=sha(expected_raw),
                      source_fixture_sha256=sha(source), runtime_versions=versions,
                      preimport_dotenv_disabled=True, single_connect_attempt_requested=True)
        asyncio.run(exercise(native, fixtures, expected, source, work, result))
        need(result["close"].get("completed") is True and result["close"].get("client_cleared") is True and
             result["close"].get("context_cleared") is True and
             result["close"].get("underlying_client_connected_after_close") is False, "Original close completion not observed")
        result["passed"] = True
    except BaseException as error:
        result["error_class"] = type(error).__name__
        result["error"] = str(error)
    finally:
        save_exclusive(work / "result.json", result)
    print("H0_LANGROID_COMPONENT_RESULT " + json.dumps({"passed": result["passed"]}))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
