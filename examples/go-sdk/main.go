package main

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"runtime/debug"
	"sort"
	"strings"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

const binarySHA = "444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1"

type comparison struct {
	Session  int    `json:"session"`
	Tool     string `json:"tool"`
	Input    string `json:"input"`
	Bytes    int    `json:"input_utf8_bytes"`
	Expected string `json:"expected"`
	Actual   string `json:"actual"`
}
type buildIdentity struct {
	GoVersion  string            `json:"go_version"`
	MainModule string            `json:"main_module"`
	SDKPath    string            `json:"sdk_path"`
	SDKVersion string            `json:"sdk_version"`
	SDKSum     string            `json:"sdk_sum"`
	Settings   map[string]string `json:"settings"`
}

type report struct {
	BuildIdentity buildIdentity `json:"build_identity"`

	Passed      bool             `json:"passed"`
	Scope       string           `json:"scope"`
	GoVersion   string           `json:"go_version"`
	SDK         string           `json:"sdk"`
	BinarySHA   string           `json:"binary_sha256"`
	BinaryBytes int              `json:"binary_bytes"`
	Sessions    []map[string]any `json:"sessions"`
	PingChecks  int              `json:"ping_checks"`
	Comparisons []comparison     `json:"comparisons"`
	Error       string           `json:"error,omitempty"`
}

func identifyBuild(r *report) error {
	info, ok := debug.ReadBuildInfo()
	if !ok {
		return fmt.Errorf("running client build information is unavailable")
	}
	identity := buildIdentity{GoVersion: info.GoVersion, MainModule: info.Main.Path, Settings: map[string]string{}}
	for _, setting := range info.Settings {
		switch setting.Key {
		case "GOOS", "GOARCH", "GOAMD64", "CGO_ENABLED", "-compiler":
			identity.Settings[setting.Key] = setting.Value
		}
	}
	for _, dependency := range info.Deps {
		if dependency.Path == "github.com/modelcontextprotocol/go-sdk" {
			if dependency.Version != "v1.2.0" || dependency.Replace != nil {
				return fmt.Errorf("running client SDK identity mismatch")
			}
			identity.SDKPath = dependency.Path
			identity.SDKVersion = dependency.Version
			identity.SDKSum = dependency.Sum
		}
	}
	if identity.SDKPath == "" {
		return fmt.Errorf("running client SDK build information is unavailable")
	}
	r.BuildIdentity = identity
	r.GoVersion = info.GoVersion
	r.SDK = identity.SDKPath + " " + identity.SDKVersion
	return nil
}

func run(r *report) error {
	arguments := os.Args[1:]
	var binaryArgument, workRoot string
	switch {
	case len(arguments) == 1:
		// Preserve the original literal single-path form, including -name.exe.
		binaryArgument = arguments[0]
	case len(arguments) == 3 && arguments[0] == "--work-root":
		workRoot = arguments[1]
		binaryArgument = arguments[2]
	default:
		return fmt.Errorf("usage: trial.exe [--work-root FOLDER] PATH_TO_RELEASED_H0_MCP")
	}
	if workRoot == "" {
		executable, err := os.Executable()
		if err != nil {
			return err
		}
		workRoot = filepath.Join(filepath.Dir(executable), ".h0-go-sdk-replay-cache")
	}
	binary, err := filepath.Abs(binaryArgument)
	if err != nil {
		return err
	}
	if runtime.GOOS == "windows" && !strings.EqualFold(filepath.Ext(binary), ".exe") {
		return fmt.Errorf("Windows replay requires an explicit .exe path")
	}
	staged, err := stageNative(binary, workRoot)
	if err != nil {
		return err
	}
	defer staged.Close()
	r.BinarySHA = staged.SHA
	r.BinaryBytes = staged.Size
	cases := []string{"", "H0 native", "line1\nline2\r\tend", "한글 😀 \"quoted\" \\ path", "zero\x00byte", strings.Repeat("H0", 2048)}
	for number := 1; number <= 2; number++ {
		if err := sessionTrial(r, number, cases, staged.Path); err != nil {
			return err
		}
	}
	r.Passed = true
	return nil
}

func sessionTrial(r *report, number int, cases []string, binary string, arguments ...string) (err error) {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	command := exec.CommandContext(ctx, binary, arguments...)
	command.WaitDelay = 3 * time.Second
	client := mcp.NewClient(&mcp.Implementation{Name: "h0-localagi-sdk-trial", Version: "0.1.0"}, nil)
	session, err := client.Connect(ctx, &mcp.CommandTransport{Command: command}, nil)
	if err != nil {
		return fmt.Errorf("session %d initialize: %w", number, err)
	}
	observation := map[string]any{"number": number, "native_pid": command.Process.Pid}
	r.Sessions = append(r.Sessions, observation)
	defer func() {
		if closeErr := session.Close(); err == nil && closeErr != nil {
			err = fmt.Errorf("session close: %w", closeErr)
		}
		if command.ProcessState != nil {
			observation["native_exited"] = command.ProcessState.Exited()
			observation["native_exit_code"] = command.ProcessState.ExitCode()
		} else {
			observation["native_exited"] = false
		}
		if observation["native_exited"] != true && err == nil {
			err = fmt.Errorf("native child was not reaped after close")
		}
		if (command.ProcessState == nil || !command.ProcessState.Success()) && err == nil {
			err = fmt.Errorf("native child did not exit successfully")
		}
	}()
	tools, err := session.ListTools(ctx, nil)
	if err != nil {
		return err
	}
	names := []string{}
	for _, tool := range tools.Tools {
		names = append(names, tool.Name)
	}
	sort.Strings(names)
	if strings.Join(names, ",") != "h0_base64,h0_cabi_layout,h0_merkle_root,h0_sha256" {
		return fmt.Errorf("unexpected tools: %v", names)
	}
	init := session.InitializeResult()
	observation["protocol"] = init.ProtocolVersion
	observation["server"] = init.ServerInfo
	observation["tools"] = names
	for _, input := range cases {
		if err := session.Ping(ctx, nil); err != nil {
			return fmt.Errorf("pre-call health check: %w", err)
		}
		r.PingChecks++
		digest := sha256.Sum256([]byte(input))
		checks := [][2]string{{"h0_base64", base64.StdEncoding.EncodeToString([]byte(input))}, {"h0_sha256", hex.EncodeToString(digest[:])}}
		for _, check := range checks {
			value, err := session.CallTool(ctx, &mcp.CallToolParams{Name: check[0], Arguments: map[string]any{"input": input}})
			if err != nil {
				return fmt.Errorf("%s: %w", check[0], err)
			}
			if value.IsError || len(value.Content) != 1 {
				return fmt.Errorf("unexpected tool result shape: %s", check[0])
			}
			text, ok := value.Content[0].(*mcp.TextContent)
			if !ok {
				return fmt.Errorf("unexpected content type")
			}
			row := comparison{number, check[0], input, len([]byte(input)), check[1], text.Text}
			r.Comparisons = append(r.Comparisons, row)
			if row.Actual != row.Expected {
				return fmt.Errorf("reference mismatch: %s session %d", check[0], number)
			}
		}
	}
	return nil
}

func main() {
	r := report{Scope: "Windows Go MCP SDK v1.2.0 direct stdio and ping trial; LocalAGI application and model behavior not tested", GoVersion: runtime.Version()}
	err := identifyBuild(&r)
	if err == nil {
		err = run(&r)
	}
	if err != nil {
		r.Error = err.Error()
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if encodeErr := encoder.Encode(r); encodeErr != nil {
		fmt.Fprintln(os.Stderr, encodeErr)
		os.Exit(1)
	}
	if err != nil {
		os.Exit(1)
	}
}
