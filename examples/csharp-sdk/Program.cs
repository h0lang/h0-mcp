using System.Security.Cryptography;
using System.Text.Json;
using System.Reflection;
using ModelContextProtocol;
using ModelContextProtocol.Client;
using ModelContextProtocol.Protocol;

if (args.Length != 3)
    throw new ArgumentException("Usage: H0Replay <native-executable> <fixtures.json> <new-results.json>");
var native = Path.GetFullPath(args[0]);
var bytes = await File.ReadAllBytesAsync(native);
var digest = Convert.ToHexStringLower(SHA256.HashData(bytes));
if (bytes.Length != 59904 || digest != "17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232")
    throw new InvalidDataException("Native 0.1.11 executable size or SHA256 differs from the pinned release.");
using var fixtureDocument = JsonDocument.Parse(await File.ReadAllBytesAsync(args[1]));
var fixtures = fixtureDocument.RootElement;
await using var destination = new FileStream(args[2], FileMode.CreateNew, FileAccess.Write);
using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(60));
var outcomes = new List<object>();
var sessions = new List<object>();
var stderr = new List<string>();
var completed = false;

Dictionary<string, object?> Arguments(JsonElement item) => item.GetProperty("arguments")
    .EnumerateObject().ToDictionary(x => x.Name, x => (object?)x.Value.Clone());

async Task Positive(McpClient client, JsonElement item, int session)
{
    var result = await client.CallToolAsync(item.GetProperty("tool").GetString()!, Arguments(item),
        cancellationToken: deadline.Token);
    var content = result.Content.OfType<TextContentBlock>().ToArray();
    var expected = item.GetProperty("expected").GetString();
    if (result.IsError == true || result.Content.Count != 1 || content.Length != 1 || content[0].Text != expected)
        throw new InvalidDataException("Reference mismatch: " + item.GetProperty("label").GetString());
    outcomes.Add(new { session, label = item.GetProperty("label").GetString(),
        tool = item.GetProperty("tool").GetString(), input = item.GetProperty("arguments").Clone(),
        expected, result = JsonSerializer.SerializeToElement(result), passed = true });
}

try
{
    for (var session = 0; session < 2; session++)
    {
        var childEnvironment = new Dictionary<string, string?>();
        foreach (var key in new[] { "SystemRoot", "WINDIR", "TEMP", "TMP" })
            childEnvironment[key] = Environment.GetEnvironmentVariable(key);
        await using (var client = await McpClient.CreateAsync(
            new StdioClientTransport(new StdioClientTransportOptions
            {
                Name = "H0 native replay",
                Command = native,
                WorkingDirectory = Path.GetDirectoryName(native),
                Arguments = [],
                InheritEnvironmentVariables = false,
                EnvironmentVariables = childEnvironment,
                StandardErrorLines = line => { lock (stderr) stderr.Add(line); }
            }),
            new McpClientOptions
            {
                ProtocolVersion = "2024-11-05",
                InitializationTimeout = TimeSpan.FromSeconds(60)
            }, cancellationToken: deadline.Token))
        {
            if (client.ServerInfo?.Version != "0.1.11")
                throw new InvalidDataException("Unexpected server version.");
            if (client.NegotiatedProtocolVersion != "2024-11-05")
                throw new InvalidDataException("Unexpected negotiated protocol.");
            var tools = await client.ListToolsAsync(cancellationToken: deadline.Token);
            var names = tools.Select(x => x.Name).Order().ToArray();
            var expectedNames = new[] { "h0_base64", "h0_base64_decode", "h0_cabi_layout", "h0_merkle_root", "h0_sha256" };
            if (!names.SequenceEqual(expectedNames))
                throw new InvalidDataException("Five-tool discovery differs.");
            sessions.Add(new { session, server = JsonSerializer.SerializeToElement(client.ServerInfo),
                explicitly_selected_protocol = "2024-11-05", negotiated_protocol = client.NegotiatedProtocolVersion, tools = names });
            if (session == 0)
            {
                foreach (var item in fixtures.GetProperty("positive").EnumerateArray())
                    await Positive(client, item, session);
                var recoveries = fixtures.GetProperty("recovery");
                var index = 0;
                foreach (var item in fixtures.GetProperty("negative").EnumerateArray())
                {
                    var caught = false;
                    try
                    {
                        await client.CallToolAsync(item.GetProperty("tool").GetString()!, Arguments(item),
                            cancellationToken: deadline.Token);
                    }
                    catch (McpProtocolException error) when ((int)error.ErrorCode == -32602)
                    {
                        caught = true;
                        outcomes.Add(new { session, label = item.GetProperty("label").GetString(),
                            tool = item.GetProperty("tool").GetString(), input = item.GetProperty("arguments").Clone(),
                            exception_type = error.GetType().FullName, error_code = (int)error.ErrorCode,
                            message = error.Message, passed = true });
                    }
                    if (!caught)
                        throw new InvalidDataException("Expected -32602 was not raised.");
                    await Positive(client, recoveries[index++], session);
                }
            }
            else
                foreach (var item in fixtures.GetProperty("reconnect").EnumerateArray())
                    await Positive(client, item, session);
        }
    }
    if (outcomes.Count != 35 || sessions.Count != 2)
        throw new InvalidDataException("Replay coverage count differs.");
    completed = true;
}
finally
{
    await JsonSerializer.SerializeAsync(destination, new { completed, sdk_package = "ModelContextProtocol.Core",
        sdk_version = "2.4.1", sdk_assembly = typeof(McpClient).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion,
        sdk_assembly_sha256 = Convert.ToHexStringLower(SHA256.HashData(await File.ReadAllBytesAsync(typeof(McpClient).Assembly.Location))),
        runtime = Environment.Version.ToString(), os = Environment.OSVersion.ToString(),
        native_path = native, native_bytes = bytes.Length, native_sha256 = digest,
        sessions, outcomes, stderr, model_calls = 0, client_disposal_scope = "Both await using scopes completed on success; native OS reaping not independently inspected." },
        new JsonSerializerOptions { WriteIndented = true });
}
Console.WriteLine("H0 C# MCP SDK: two discoveries and 35 tool outcomes passed without a model.");
