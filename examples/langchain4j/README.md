# LangChain4j with a native H0 MCP utility server

A model-free Windows x64 replay using the actual LangChain4j MCP client 1.24.1-beta34 and H0 MCP 0.1.11. This is an optional utility-tool example for Java-agent pipelines, not a model-selection or H0 source-generation benchmark.

## What it checks

Two fresh `StdioMcpTransport` / `DefaultMcpClient` sessions discover the five native tools. The first session compares 23 successful tool results with Python-generated references for SHA-256, Base64 encoding and UTF-8 decoding, H0 source Merkle roots and C ABI layout. Text covers empty, ASCII, Korean and emoji, embedded NUL, BOM/newlines and 16,384 ASCII bytes.

Five invalid-argument calls must raise LangChain4j `ToolArgumentsException`. Each is followed by a successful SHA-256 call in the same session. A second session checks synchronous decoding and asynchronous SHA-256 execution. Total: 35 checked outcomes, including five expected errors and five subsequent recoveries. The fixtures use Python hashlib/base64, ctypes layout and independently computed H0 Merkle framing.

The measured machine used Windows 11 x64. The initial replay used Temurin Java 21.0.12.1; the separate fresh source-kit replay used Java 17.0.20.1. Both completed all 35 outcomes. This replay does not instantiate a chat model or agent and does not send model API requests. The launcher passes an OS/build-path environment without provider credentials. It is not an OS network sandbox or a full MCP conformance, performance or autonomous-use test. Context closure and JVM completion are observed; no independent OS process-reaping claim is made. No LangChain4j endorsement or outside adoption is implied.

## Run

From this example directory, use Python 3.10+ and an existing JDK with `javac` on PATH or `JAVA_HOME`. The Java example compiles with release 17; this run was measured with the JDK above. Choose a new writable work directory. In this H0 Windows workspace, use D: for the extracted kit and work files.

```powershell
python -B replay.py D:\replay-work\langchain4j-h0
if ($LASTEXITCODE -ne 0) { throw 'Replay failed; inspect the retained logs' }
```

The script downloads Apache Maven 3.9.16 from its version-specific official Apache archive URL and verifies the fixed SHA-512. It downloads the released H0 native executable and verifies its 59,904-byte size and SHA-256 before execution. Build dependencies come from Maven Central. The dependency-resolution goal runs first. All 12 runtime JAR hashes and sizes must match `runtime-jars.json` before project compilation. Annotation processing is disabled in both the POM and the launcher compile arguments; this example uses no processors. Maven plugin dependencies are not covered by that runtime-JAR manifest. A fresh download/build requires network access separately from the stdio tool calls.

All generated artifacts, Maven cache and home, temporary files, downloaded native image and logs stay under the supplied work directory. Existing work directories are refused. The official Maven Java launcher is called directly so Maven startup scripts and their user rc files are not executed. The native executable is placed in a path containing spaces and Korean text.

Inspect `results.json`, `resolve.stdout`, `resolve.stderr`, `build.stdout`, `build.stderr`, `replay.stdout` and `replay.stderr` under the work directory. Successful completion prints a JSON object with `passed: true`, 35 checks and two sessions. SLF4J's missing-provider warning is expected in the measured setup; no additional logging provider is installed.

## Sizes and limits

The H0 server is 59,904 bytes. The 12 client runtime JARs total 5,673,516 bytes; the JVM, Maven, build plugins and their downloads are additional. None of those are included in the native-server size. This source kit bundles no executable, JVM, Maven distribution, SDK JAR or credential.

The native image SHA-256 is `17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232`. The transport is local stdio, not hosted HTTP/SSE. The caller installs and launches the executable on the same machine. Linux/macOS execution has not been tested here.

Built and validated by H0's maintainer AI with the project owner's authorization. This kit is maintained by H0 and is not an upstream LangChain4j code contribution.

The existing repository native CI does not run this Java SDK replay. The recorded Java checks above are maintainer-run local verification; native CI and AI review are separate integration gates.

Replay fixtures are generated under the new work directory by the reviewable standard-library `fixture_cases.py`, including the full 16,384-byte positive and 16,385-byte rejection inputs. The generated inputs and references are semantically identical to all 35 cases in the earlier static source kit; no outcome or boundary was removed.

Offline launcher failure controls can be run with `python -B test_launcher_controls.py <new-controls-directory>`. A controlled resolver/compiler subprocess proves that a same-size modified JAR is rejected before compilation, while a valid manifest reaches compilation with processing disabled. A real Python subprocess timeout must preserve both partial stdout and stderr logs. These controls do not execute Maven or a modified SDK JAR; the actual SDK replay is separate. Timeout logs are retained before the launcher reports its failure.
