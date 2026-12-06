package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strings"
	"time"

	einomcp "github.com/cloudwego/eino-ext/components/tool/mcp"
	"github.com/cloudwego/eino/components/tool"
	"github.com/mark3labs/mcp-go/client"
	"github.com/mark3labs/mcp-go/mcp"
)

type Case struct {
	Label     string          `json:"label"`
	Tool      string          `json:"tool"`
	Arguments json.RawMessage `json:"arguments"`
	Expected  string          `json:"expected"`
}
type Fixtures struct {
	Positive  []Case `json:"positive"`
	Negative  []Case `json:"negative"`
	Recovery  []Case `json:"recovery"`
	Reconnect []Case `json:"reconnect"`
}
type Outcome struct {
	Session               int    `json:"session"`
	Label                 string `json:"label"`
	Tool                  string `json:"tool"`
	RawResult             string `json:"raw_result,omitempty"`
	Text                  string `json:"text"`
	Error                 string `json:"error,omitempty"`
	InvalidParamsSentinel bool   `json:"invalid_params_sentinel,omitempty"`
}
type Session struct {
	Number      int      `json:"number"`
	Protocol    string   `json:"protocol"`
	Tools       []string `json:"tools"`
	CloseCalled bool     `json:"close_called"`
	CloseError  string   `json:"close_error,omitempty"`
	Stderr      string   `json:"stderr"`
}
type Report struct {
	Go           string     `json:"go"`
	NativeSHA256 string     `json:"native_sha256"`
	NativeBytes  int        `json:"native_bytes"`
	Sessions     []*Session `json:"sessions"`
	Outcomes     []Outcome  `json:"outcomes"`
	Error        string     `json:"error,omitempty"`
	Passed       bool       `json:"passed"`
}

func invoke(ctx context.Context, session int, t tool.InvokableTool, c Case, negative bool, r *Report) error {
	callCtx, cancel := context.WithTimeout(ctx, 20*time.Second)
	defer cancel()
	raw, err := t.InvokableRun(callCtx, string(c.Arguments))
	o := Outcome{Session: session, Label: c.Label, Tool: c.Tool, RawResult: raw}
	if err != nil {
		o.Error = err.Error()
		o.InvalidParamsSentinel = errors.Is(err, mcp.ErrInvalidParams)
	}
	if negative {
		r.Outcomes = append(r.Outcomes, o)
		if err == nil || !o.InvalidParamsSentinel {
			return fmt.Errorf("%s: expected SDK invalid-params sentinel, got %v", c.Label, err)
		}
		return nil
	}
	if err != nil {
		r.Outcomes = append(r.Outcomes, o)
		return fmt.Errorf("%s: %w", c.Label, err)
	}
	var result struct {
		IsError bool `json:"isError"`
		Content []struct {
			Type string  `json:"type"`
			Text *string `json:"text"`
		} `json:"content"`
	}
	if e := json.Unmarshal([]byte(raw), &result); e != nil {
		o.Error = fmt.Sprintf("%s: decode adapter result: %v", c.Label, e)
		r.Outcomes = append(r.Outcomes, o)
		return errors.New(o.Error)
	}
	if result.IsError || len(result.Content) != 1 || result.Content[0].Type != "text" || result.Content[0].Text == nil {
		o.Error = fmt.Sprintf("%s: invalid result shape", c.Label)
		r.Outcomes = append(r.Outcomes, o)
		return errors.New(o.Error)
	}
	o.Text = *result.Content[0].Text
	if o.Text != c.Expected {
		o.Error = fmt.Sprintf("%s: reference mismatch", c.Label)
	}
	r.Outcomes = append(r.Outcomes, o)
	if o.Error != "" {
		return errors.New(o.Error)
	}
	return nil
}

func sessionRun(native string, n int, f Fixtures, report *Report) (runErr error) {
	ctx, cancel := context.WithTimeout(context.Background(), 100*time.Second)
	defer cancel()
	cli, err := client.NewStdioMCPClient(native, nil)
	if err != nil {
		return err
	}
	s := &Session{Number: n}
	report.Sessions = append(report.Sessions, s)
	stderrCh := make(chan string, 1)
	if reader, ok := client.GetStderr(cli); ok {
		go func() { b, _ := io.ReadAll(reader); stderrCh <- string(b) }()
	} else {
		stderrCh <- "stderr reader unavailable"
	}
	defer func() {
		s.CloseCalled = true
		if e := cli.Close(); e != nil {
			s.CloseError = e.Error()
			if runErr == nil {
				runErr = e
			}
		}
		select {
		case s.Stderr = <-stderrCh:
		case <-time.After(5 * time.Second):
			s.Stderr = "stderr reader did not finish"
			if runErr == nil {
				runErr = errors.New(s.Stderr)
			}
		}
		if s.Stderr != "" && runErr == nil {
			runErr = fmt.Errorf("native stderr: %s", s.Stderr)
		}
	}()
	request := mcp.InitializeRequest{}
	request.Params.ProtocolVersion = "2024-11-05"
	request.Params.ClientInfo = mcp.Implementation{Name: "h0-eino-legacy-replay", Version: "1"}
	initialized, err := cli.Initialize(ctx, request)
	if err != nil {
		return err
	}
	s.Protocol = initialized.ProtocolVersion
	if s.Protocol != "2024-11-05" {
		return fmt.Errorf("unexpected protocol %s", s.Protocol)
	}
	tools, err := einomcp.GetTools(ctx, &einomcp.Config{Cli: cli})
	if err != nil {
		return err
	}
	byName := map[string]tool.InvokableTool{}
	for _, t := range tools {
		info, e := t.Info(ctx)
		if e != nil {
			return e
		}
		inv, ok := t.(tool.InvokableTool)
		if !ok {
			return errors.New("not invokable")
		}
		if _, exists := byName[info.Name]; exists {
			return errors.New("duplicate tool")
		}
		byName[info.Name] = inv
		s.Tools = append(s.Tools, info.Name)
	}
	sort.Strings(s.Tools)
	expected := []string{"h0_base64", "h0_base64_decode", "h0_cabi_layout", "h0_merkle_root", "h0_sha256"}
	if fmt.Sprint(s.Tools) != fmt.Sprint(expected) {
		return fmt.Errorf("unexpected tools: %v", s.Tools)
	}
	run := func(c Case, negative bool) error {
		t, ok := byName[c.Tool]
		if !ok {
			return fmt.Errorf("missing %s", c.Tool)
		}
		return invoke(ctx, n, t, c, negative, report)
	}
	if n == 1 {
		for _, c := range f.Positive {
			if e := run(c, false); e != nil {
				return e
			}
		}
		if len(f.Negative) != len(f.Recovery) {
			return errors.New("recovery fixture count")
		}
		for i, c := range f.Negative {
			if e := run(c, true); e != nil {
				return e
			}
			if e := run(f.Recovery[i], false); e != nil {
				return e
			}
		}
	} else {
		for _, c := range f.Reconnect {
			if e := run(c, false); e != nil {
				return e
			}
		}
	}
	return nil
}

func run(native, fixtures string, r *Report) error {
	if runtime.GOOS != "windows" || !filepath.IsAbs(native) || !strings.EqualFold(filepath.Ext(native), ".exe") {
		return errors.New("native path must be absolute with an explicit .exe suffix on Windows")
	}
	b, err := os.ReadFile(native)
	if err != nil {
		return err
	}
	sum := sha256.Sum256(b)
	r.NativeSHA256 = hex.EncodeToString(sum[:])
	r.NativeBytes = len(b)
	if len(b) != 59904 || r.NativeSHA256 != "17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232" {
		return errors.New("native identity mismatch")
	}
	b, err = os.ReadFile(fixtures)
	if err != nil {
		return err
	}
	var f Fixtures
	if err = json.Unmarshal(b, &f); err != nil {
		return err
	}
	if len(f.Positive) != 23 || len(f.Negative) != 5 || len(f.Recovery) != 5 || len(f.Reconnect) != 2 {
		return errors.New("fixture counts")
	}
	for n := 1; n <= 2; n++ {
		if err = sessionRun(native, n, f, r); err != nil {
			return err
		}
	}
	if len(r.Outcomes) != 35 {
		return errors.New("outcome count")
	}
	return nil
}

func main() {
	if len(os.Args) != 4 {
		fmt.Fprintln(os.Stderr, "usage: replay NATIVE FIXTURES OUTPUT")
		os.Exit(2)
	}
	r := Report{Go: runtime.Version()}
	err := run(os.Args[1], os.Args[2], &r)
	r.Passed = err == nil
	if err != nil {
		r.Error = err.Error()
	}
	b, e := json.MarshalIndent(r, "", "  ")
	if e != nil {
		panic(e)
	}
	if e = os.WriteFile(os.Args[3], append(b, '\n'), 0600); e != nil {
		panic(e)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	fmt.Println("Passed 35 Eino InvokableRun outcomes across two legacy native MCP sessions.")
}
