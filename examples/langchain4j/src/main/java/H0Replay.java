import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import dev.langchain4j.agent.tool.ToolExecutionRequest;
import dev.langchain4j.exception.ToolArgumentsException;
import dev.langchain4j.mcp.client.DefaultMcpClient;
import dev.langchain4j.mcp.client.McpClient;
import dev.langchain4j.mcp.client.transport.stdio.StdioMcpTransport;
import dev.langchain4j.service.tool.ToolExecutionResult;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.time.Duration;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import java.util.stream.Collectors;

public class H0Replay {
    static final ObjectMapper JSON = new ObjectMapper();
    static final String SHA = "17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232";
    static final Set<String> TOOLS = Set.of("h0_sha256", "h0_base64", "h0_base64_decode", "h0_merkle_root", "h0_cabi_layout");

    static void require(boolean condition, String message) {
        if (!condition) throw new IllegalStateException(message);
    }

    static String digest(Path path) throws Exception {
        return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(Files.readAllBytes(path)));
    }

    static ToolExecutionRequest request(JsonNode fixture) {
        return ToolExecutionRequest.builder().name(fixture.get("tool").asText())
                .arguments(fixture.get("arguments").toString()).build();
    }

    static void positive(McpClient client, JsonNode fixture, List<Map<String, Object>> rows, int session, boolean async) throws Exception {
        ToolExecutionResult result = async
                ? client.executeToolAsync(request(fixture), null).get(15, TimeUnit.SECONDS)
                : client.executeTool(request(fixture));
        require(!result.isError(), "Unexpected tool error: " + fixture.get("label"));
        String actual = result.resultText();
        require(actual.equals(fixture.get("expected").asText()), "Reference mismatch: " + fixture.get("label"));
        rows.add(Map.of("session", session, "label", fixture.get("label").asText(), "tool", fixture.get("tool").asText(),
                "async", async, "result", actual, "passed", true));
    }

    public static void main(String[] args) throws Exception {
        require(args.length == 3, "Usage: H0Replay NATIVE_EXE FIXTURES_JSON NEW_RESULTS_JSON");
        Path nativeExe = Path.of(args[0]).toAbsolutePath();
        Path output = Path.of(args[2]);
        require(!Files.exists(output), "Result path must be new");
        require(Files.size(nativeExe) == 59904 && digest(nativeExe).equals(SHA), "Wrong native image");
        JsonNode fixtures = JSON.readTree(Path.of(args[1]).toFile());
        List<Map<String, Object>> rows = new ArrayList<>();
        List<Map<String, Object>> sessions = new ArrayList<>();
        for (int session = 1; session <= 2; session++) {
            var transport = StdioMcpTransport.builder().command(List.of(nativeExe.toString()))
                    .environment(Map.of("TEMP", System.getenv("TEMP"), "TMP", System.getenv("TMP")))
                    .logEvents(false).build();
            try (McpClient client = DefaultMcpClient.builder().transport(transport)
                    .clientName("H0 LangChain4j replay").initializationTimeout(Duration.ofSeconds(15))
                    .toolExecutionTimeout(Duration.ofSeconds(15)).build()) {
                Set<String> discovered = client.listTools().stream().map(t -> t.name()).collect(Collectors.toSet());
                require(discovered.equals(TOOLS), "Wrong tool inventory");
                if (session == 1) {
                    for (JsonNode fixture : fixtures.get("positive")) positive(client, fixture, rows, session, false);
                    int recovery = 0;
                    for (JsonNode fixture : fixtures.get("negative")) {
                        boolean rejected = false;
                        try {
                            client.executeTool(request(fixture));
                        } catch (ToolArgumentsException expected) {
                            rejected = true;
                            rows.add(Map.of("session", session, "label", fixture.get("label").asText(),
                                    "tool", fixture.get("tool").asText(), "error_type", expected.getClass().getName(), "passed", true));
                        }
                        require(rejected, "Bad arguments were accepted: " + fixture.get("label"));
                        positive(client, fixtures.get("recovery").get(recovery++), rows, session, false);
                    }
                } else {
                    positive(client, fixtures.get("reconnect").get(0), rows, session, false);
                    positive(client, fixtures.get("reconnect").get(1), rows, session, true);
                }
                sessions.add(Map.of("session", session, "tools", discovered.stream().sorted().toList()));
            }
        }
        require(rows.size() == 35 && digest(nativeExe).equals(SHA), "Incomplete replay or changed native image");
        Map<String, Object> report = new LinkedHashMap<>();
        report.put("passed", true); report.put("langchain4j_mcp", "1.24.1-beta34");
        report.put("java", System.getProperty("java.runtime.version")); report.put("platform", System.getProperty("os.name"));
        report.put("native_release", "0.1.11"); report.put("native_bytes", Files.size(nativeExe)); report.put("native_sha256", SHA);
        report.put("checks", rows.size()); report.put("rows", rows); report.put("sessions", sessions);
        report.put("model_calls", 0); report.put("scope", "Direct model-free MCP client calls; sync, async and fresh-session replay. No autonomous selection, performance, full conformance or external adoption claim.");
        JSON.writerWithDefaultPrettyPrinter().writeValue(output.toFile(), report);
        System.out.println("H0_LANGCHAIN4J_REPLAY_PASSED checks=" + rows.size() + " model_calls=0");
    }
}
