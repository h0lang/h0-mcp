package main

import (
	"context"
	"encoding/json"
	"strings"
	"testing"

	"github.com/cloudwego/eino/components/tool"
	"github.com/cloudwego/eino/schema"
)

// This data-only adapter double exercises diagnostic retention, not native calls.
type responseFixture struct{ raw string }

func (f responseFixture) Info(context.Context) (*schema.ToolInfo, error) { return nil, nil }
func (f responseFixture) InvokableRun(context.Context, string, ...tool.Option) (string, error) {
	return f.raw, nil
}

func TestRetainAdapterValidationFailures(t *testing.T) {
	cases := []struct{ name, raw, message string }{
		{"empty-response", "", "decode adapter result"},
		{"malformed-json", "{", "decode adapter result"},
		{"empty-content", `{"content":[]}`, "invalid result shape"},
		{"non-text-content", `{"content":[{"type":"image","text":"x"}]}`, "invalid result shape"},
		{"tool-error", `{"isError":true,"content":[{"type":"text","text":"error"}]}`, "invalid result shape"},
		{"multiple-content", `{"content":[{"type":"text","text":"a"},{"type":"text","text":"b"}]}`, "invalid result shape"},
		{"reference-mismatch", `{"content":[{"type":"text","text":"wrong"}]}`, "reference mismatch"},
		{"missing-text", `{"content":[{"type":"text"}]}`, "invalid result shape"},
		{"null-text", `{"content":[{"type":"text","text":null}]}`, "invalid result shape"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			label := "diagnostic-" + tc.name
			r := Report{}
			expected := "expected"
			if tc.name == "missing-text" || tc.name == "null-text" {
				expected = ""
			}
			c := Case{Label: label, Tool: "fixture", Arguments: []byte(`{}`), Expected: expected}
			err := invoke(context.Background(), 1, responseFixture{tc.raw}, c, false, &r)
			if err == nil || !strings.Contains(err.Error(), label) || !strings.Contains(err.Error(), tc.message) {
				t.Fatalf("missing labeled validation error: %v", err)
			}
			if len(r.Outcomes) != 1 {
				t.Fatalf("want exactly one retained outcome, got %d", len(r.Outcomes))
			}
			o := r.Outcomes[0]
			if o.Label != label || o.Tool != "fixture" || o.RawResult != tc.raw || o.Error != err.Error() || o.Session != 1 {
				t.Fatalf("incomplete diagnostic record: %#v", o)
			}
			serialized, marshalErr := json.Marshal(r)
			if marshalErr != nil {
				t.Fatal(marshalErr)
			}
			var saved struct {
				Outcomes []map[string]json.RawMessage `json:"outcomes"`
			}
			if e := json.Unmarshal(serialized, &saved); e != nil {
				t.Fatal(e)
			}
			raw, present := saved.Outcomes[0]["raw_result"]
			var retained string
			if !present || json.Unmarshal(raw, &retained) != nil || retained != tc.raw {
				t.Fatalf("serialized report lost raw adapter response: %s", serialized)
			}

		})
	}
}

func TestRetainSuccessfulAdapterResultOnce(t *testing.T) {
	for _, value := range []string{"ok", ""} {
		name := "text"
		if value == "" {
			name = "empty-text"
		}
		t.Run(name, func(t *testing.T) {
			raw := `{"content":[{"type":"text","text":"` + value + `"}]}`
			r := Report{}
			err := invoke(context.Background(), 1, responseFixture{raw}, Case{Label: "success", Tool: "fixture", Arguments: []byte(`{}`), Expected: value}, false, &r)
			if err != nil || len(r.Outcomes) != 1 || r.Outcomes[0].Text != value || r.Outcomes[0].RawResult != raw || r.Outcomes[0].Error != "" {
				t.Fatalf("successful result not retained once: %v %#v", err, r.Outcomes)
			}
		})
	}
}
