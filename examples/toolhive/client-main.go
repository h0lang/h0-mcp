// SPDX-License-Identifier: Apache-2.0
// Owner-authored fixture. ToolHive and its compatibility client remain unmodified.
package main

import (
 "context"
 "crypto/sha256"
 "encoding/hex"
 "encoding/json"
 "errors"
 "fmt"
 "net/url"
 "os"
 "reflect"
 "time"

 "github.com/modelcontextprotocol/go-sdk/jsonrpc"
 thvclient "github.com/stacklok/toolhive/pkg/mcp/client"
 "github.com/stacklok/toolhive-core/mcpcompat/mcp"
)

type fixtureCase struct {
 Label string `json:"label"`
 Tool string `json:"tool"`
 Arguments map[string]any `json:"arguments"`
 SourceFixture bool `json:"source_fixture"`
 Expected *string `json:"expected"`
 ExpectedErrorCode *int64 `json:"expected_error_code"`
 ExpectedErrorMessage string `json:"expected_error_message"`
}
type fixture struct {
 Format string `json:"format"`
 SourceSHA string `json:"source_fixture_sha256"`
 Tools []map[string]any `json:"tools"`
 Cases []fixtureCase `json:"cases"`
}
type outcome struct {
 Index int `json:"index"`
 Label string `json:"label"`
 Tool string `json:"tool"`
 Text *string `json:"text,omitempty"`
 RPCCode *int64 `json:"rpc_code,omitempty"`
 RPCMessage string `json:"rpc_message,omitempty"`
 SessionIDUnchanged bool `json:"session_id_unchanged"`
 Verified bool `json:"verified"`
}
type report struct {
 Format string `json:"format"`
 Passed bool `json:"passed"`
 FixtureSHA string `json:"fixture_sha256"`
 SourceSHA string `json:"source_sha256"`
 ClientConnectAttempts int `json:"client_connect_attempts"`
 ExplicitTransport string `json:"explicit_transport"`
 SDKTools any `json:"SDK_decoded_tools"`
 SourceToolFieldsVerified bool `json:"source_name_description_inputSchema_verified"`
 SessionIDInitiallyPresent bool `json:"session_id_initially_present"`
 Cases []outcome `json:"cases"`
 CloseAttempts int `json:"Close_attempts"`
 CloseSucceeded bool `json:"Close_succeeded"`
 Error string `json:"error,omitempty"`
 NativeContainerTerminationClaimed bool `json:"native_container_termination_claimed"`
 ModelCalls int `json:"model_calls"`
}
func digest(b []byte) string { x:=sha256.Sum256(b);return hex.EncodeToString(x[:]) }
func projectTools(v []map[string]any) []map[string]any {
 out:=make([]map[string]any,0,len(v))
 for _,t:=range v {out=append(out,map[string]any{"name":t["name"],"description":t["description"],"inputSchema":t["inputSchema"]})}
 return out
}
func exercise(r *report, endpoint, fixturePath, sourcePath string) (runErr error) {
 parsed,err:=url.Parse(endpoint)
 if err!=nil || parsed.Scheme!="http" || parsed.Hostname()!="127.0.0.1" || parsed.Port()=="" || parsed.Path!="/mcp" || parsed.User!=nil || parsed.RawQuery!="" || parsed.Fragment!="" {return fmt.Errorf("expected owned loopback HTTP /mcp endpoint")}
 raw,err:=os.ReadFile(fixturePath);if err!=nil{return err};r.FixtureSHA=digest(raw)
 if r.FixtureSHA!="505ea1cba2bf82b958c27970d00d2d5798dac4b5c09f9c67136531213492b4b3" {return fmt.Errorf("fixture identity mismatch")}
 var f fixture;if err=json.Unmarshal(raw,&f);err!=nil{return err}
 source,err:=os.ReadFile(sourcePath);if err!=nil{return err};r.SourceSHA=digest(source)
 if f.Format!="h0-selected-MCP-cases-v1" || len(f.Cases)!=14 || len(f.Tools)!=4 || r.SourceSHA!=f.SourceSHA || r.SourceSHA!="a5685d87def816b23a41f4204697c8f863ebfd6adc3d6feebc3f626f907e397e" {return fmt.Errorf("unexpected fixture or source identity")}
 ctx,cancel:=context.WithTimeout(context.Background(),4*time.Minute);defer cancel()
 r.ClientConnectAttempts++;r.ExplicitTransport="streamable-http"
 c,err:=thvclient.Connect(ctx,endpoint,r.ExplicitTransport,"h0-toolhive-owner-fixture")
 if err!=nil {return fmt.Errorf("original ToolHive Connect: %w",err)}
 defer func(){r.CloseAttempts++;closeErr:=c.Close();r.CloseSucceeded=closeErr==nil;if closeErr!=nil{runErr=errors.Join(runErr,fmt.Errorf("original client Close: %w",closeErr))}}()
 sessionID:=c.GetSessionId();r.SessionIDInitiallyPresent=sessionID!=""
 listCtx,listCancel:=context.WithTimeout(ctx,20*time.Second)
 listed,err:=c.ListTools(listCtx,mcp.ListToolsRequest{});listCancel()
 if err!=nil{return fmt.Errorf("ListTools: %w",err)}
 if listed==nil || len(listed.Tools)!=4{return fmt.Errorf("expected four SDK tools")}
 toolsJSON,err:=json.Marshal(listed.Tools);if err!=nil{return err}
 var actual []map[string]any;if err=json.Unmarshal(toolsJSON,&actual);err!=nil{return err};r.SDKTools=actual
 if !reflect.DeepEqual(projectTools(actual),projectTools(f.Tools)){return fmt.Errorf("source-defined tool metadata differs")}
 r.SourceToolFieldsVerified=true
 for i,test:=range f.Cases {
  args:=test.Arguments;if test.SourceFixture{args=map[string]any{"source":string(source)}}
  callCtx,callCancel:=context.WithTimeout(ctx,15*time.Second)
  result,callErr:=c.CallTool(callCtx,mcp.CallToolRequest{Params:mcp.CallToolParams{Name:test.Tool,Arguments:args}})
  callCancel()
  entry:=outcome{Index:i,Label:test.Label,Tool:test.Tool,SessionIDUnchanged:c.GetSessionId()==sessionID}
  var caseErr error
  if test.ExpectedErrorCode!=nil {
   var rpcErr *jsonrpc.Error
   if callErr==nil || !errors.As(callErr,&rpcErr) {caseErr=fmt.Errorf("expected typed JSON-RPC error for %s, got %T: %v",test.Label,callErr,callErr)} else {
    code:=int64(rpcErr.Code);entry.RPCCode=&code;entry.RPCMessage=rpcErr.Message
    if code!=*test.ExpectedErrorCode || rpcErr.Message!=test.ExpectedErrorMessage {caseErr=fmt.Errorf("unexpected typed error for %s",test.Label)}
   }
  } else if test.Expected==nil {caseErr=fmt.Errorf("case lacks expected outcome")
  } else if callErr!=nil {caseErr=fmt.Errorf("%s: %w",test.Label,callErr)
  } else if result==nil || result.IsError || len(result.Content)!=1 {caseErr=fmt.Errorf("%s: expected one successful text result",test.Label)
  } else {
   var text string;isText:=false
   switch content:=result.Content[0].(type) {
   case mcp.TextContent:text=content.Text;isText=content.Type=="text"
   case *mcp.TextContent:if content!=nil{text=content.Text;isText=content.Type=="text"}
   }
   entry.Text=&text
   if !isText || text!=*test.Expected {caseErr=fmt.Errorf("%s: text differs",test.Label)}
  }
  entry.Verified=caseErr==nil && entry.SessionIDUnchanged;r.Cases=append(r.Cases,entry)
  if caseErr!=nil{return caseErr};if !entry.SessionIDUnchanged{return fmt.Errorf("session identifier changed")}
 }
 return nil
}
func main() {
 r:=report{Format:"h0-toolhive-original-client-v1",Cases:[]outcome{}}
 var err error
 if len(os.Args)!=4 {err=fmt.Errorf("usage: client URL FIXTURES_JSON SOURCE_FIXTURE")} else {err=exercise(&r,os.Args[1],os.Args[2],os.Args[3])}
 if err!=nil{r.Error=err.Error()}
 r.Passed=err==nil && len(r.Cases)==14 && r.ClientConnectAttempts==1 && r.CloseAttempts==1 && r.CloseSucceeded && r.SourceToolFieldsVerified
 encoder:=json.NewEncoder(os.Stdout);encoder.SetIndent("","  ")
 if encodeErr:=encoder.Encode(r);encodeErr!=nil{fmt.Fprintln(os.Stderr,encodeErr);os.Exit(1)}
 if !r.Passed{os.Exit(1)}
}
