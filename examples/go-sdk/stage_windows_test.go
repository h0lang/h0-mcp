package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestMain(m *testing.M) {
	if len(os.Args) > 1 && os.Args[1] == "--h0-owned-working-directory" {
		directory, err := os.Getwd()
		if err != nil {
			os.Exit(95)
		}
		json.NewEncoder(os.Stdout).Encode(directory)
		os.Exit(0)
	}

	if len(os.Args) > 1 && os.Args[1] == "--h0-owned-report-bytes" {
		json.NewEncoder(os.Stdout).Encode(map[string]any{
			"passed": true, "comparisons": make([]int, 24), "ping_checks": 12,
			"sessions": []map[string]any{{"native_exited": true, "native_exit_code": 0}, {"native_exited": true, "native_exit_code": 0}},
			"unicode":  "한글 😀",
		})
		os.Exit(0)
	}

	if len(os.Args) > 1 && os.Args[1] == "--h0-owned-native-exit-wrapper" {
		native := os.Getenv("H0_REPLAY_TEST_NATIVE_WRAPPER")
		if native == "" {
			os.Exit(94)
		}
		child := exec.Command(native)
		child.Stdin = os.Stdin
		child.Stdout = os.Stdout
		child.Stderr = os.Stderr
		if err := child.Run(); err != nil {
			os.Exit(93)
		}
		os.Exit(17)
	}
	if len(os.Args) > 1 && os.Args[1] == "--h0-owned-shadow" {
		marker := os.Getenv("H0_REPLAY_TEST_SHADOW")
		if marker == "" {
			os.Exit(94)
		}
		if err := os.WriteFile(marker, []byte("owned replacement executed"), 0600); err != nil {
			os.Exit(92)
		}
		os.Exit(91)
	}
	os.Exit(m.Run())
}

func TestNativeNonzeroExitRejectedAfterValidResponses(t *testing.T) {
	fixture, stageErr := stageNative(nativeFixture(t))
	if stageErr != nil {
		t.Fatal(stageErr)
	}
	defer fixture.Close()
	t.Setenv("H0_REPLAY_TEST_NATIVE_WRAPPER", fixture.Path)
	var result report
	err := sessionTrial(&result, 1, []string{"valid responses before exit17"}, os.Args[0], "--h0-owned-native-exit-wrapper")
	if len(result.Comparisons) != 2 || result.PingChecks != 1 || len(result.Sessions) != 1 {
		t.Fatalf("native protocol did not complete: %+v %v", result, err)
	}
	if result.Sessions[0]["native_exited"] != true || result.Sessions[0]["native_exit_code"] != 17 || err == nil {
		t.Fatalf("nonzero exit was not rejected: %+v %v", result.Sessions, err)
	}
}

func nativeFixture(t *testing.T) string {
	t.Helper()
	path := os.Getenv("H0_TEST_BINARY")
	if path == "" {
		t.Fatal("H0_TEST_BINARY must point to the released Windows fixture")
	}
	blob, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	hash := sha256.Sum256(blob)
	if len(blob) != 49152 || hex.EncodeToString(hash[:]) != binarySHA {
		t.Fatal("native fixture mismatch")
	}
	return path
}

func TestStagedImageRemainsProtectedAcrossSessions(t *testing.T) {
	fixture := nativeFixture(t)
	blob, err := os.ReadFile(fixture)
	if err != nil {
		t.Fatal(err)
	}
	source := filepath.Join(t.TempDir(), "source.exe")
	if err := os.WriteFile(source, blob, 0600); err != nil {
		t.Fatal(err)
	}
	staged, err := stageNative(source)
	if err != nil {
		t.Fatal(err)
	}
	directory := filepath.Dir(staged.Path)
	defer staged.Close()
	if staged.Path == source || !strings.EqualFold(filepath.VolumeName(staged.Path), "D:") {
		t.Fatal("image was not staged on D:")
	}
	replacement, err := os.ReadFile(os.Args[0])
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(source, replacement, 0600); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(t.TempDir(), "replacement.txt")
	t.Setenv("H0_REPLAY_TEST_SHADOW", marker)
	for number := 1; number <= 2; number++ {
		if err := os.WriteFile(staged.Path, replacement, 0600); err == nil {
			t.Fatal("staged executable was writable")
		}
		if err := os.Remove(staged.Path); err == nil {
			t.Fatal("staged executable was removable")
		}
		if err := os.Rename(staged.Path, staged.Path+".moved"); err == nil {
			t.Fatal("staged executable was renamable")
		}
		if err := os.Rename(directory, directory+".moved"); err == nil {
			t.Fatal("staging directory was renamable")
		}
		var result report
		if err := sessionTrial(&result, number, []string{"H0 protected"}, staged.Path); err != nil {
			t.Fatal(err)
		}
		if len(result.Comparisons) != 2 || result.PingChecks != 1 || len(result.Sessions) != 1 || result.Sessions[0]["native_exited"] != true || result.Sessions[0]["native_exit_code"] != 0 {
			t.Fatal("native child outcome mismatch")
		}
	}
	if _, err := os.Stat(marker); !os.IsNotExist(err) {
		t.Fatal("owned replacement executed")
	}
	staged.Close()
	if _, err := os.Stat(directory); err != nil {
		t.Fatal("staging directory was not retained")
	}
}

func TestCleanupPreservesUnownedAndReplacementFiles(t *testing.T) {
	directory := t.TempDir()
	path := filepath.Join(directory, "h0-mcp.exe")
	content := []byte("foreign file")
	if err := os.WriteFile(path, content, 0600); err != nil {
		t.Fatal(err)
	}
	staged := &stagedNative{Path: path}
	staged.Close()
	if got, err := os.ReadFile(path); err != nil || string(got) != string(content) {
		t.Fatal("cleanup changed an unowned file")
	}
	staged, err := stageNative(nativeFixture(t))
	if err != nil {
		t.Fatal(err)
	}
	path = staged.Path
	staged.Close()
	if err := os.WriteFile(path, content, 0600); err != nil {
		t.Fatal(err)
	}
	staged.Close()
	if got, err := os.ReadFile(path); err != nil || string(got) != string(content) {
		t.Fatal("repeated cleanup changed a replacement")
	}
}

func TestCacheRootOutsideDRejectedBeforeWriting(t *testing.T) {
	fixture := nativeFixture(t)
	cache := `C:\h0-cache-must-not-exist-` + filepath.Base(t.TempDir())
	command := exec.Command("pwsh", "-NoProfile", "-File", "replay.ps1", "-Binary", fixture, "-CacheRoot", cache)
	output, err := command.CombinedOutput()
	if err == nil || !strings.Contains(string(output), "CacheRoot must be on D:") {
		t.Fatalf("unexpected result: %s %v", output, err)
	}
	if _, err := os.Stat(cache); !os.IsNotExist(err) {
		t.Fatal("rejected C: cache destination exists")
	}
}

func TestCacheRootJunctionOutsideDRejectedBeforeWriting(t *testing.T) {
	fixture := nativeFixture(t)
	directory := t.TempDir()
	junction := filepath.Join(directory, "junction")
	create := exec.Command("pwsh", "-NoProfile", "-Command", `$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:H0_TEST_JUNCTION -Target 'C:\Windows' | Out-Null`)
	create.Env = append(os.Environ(), "H0_TEST_JUNCTION="+junction)
	if output, err := create.CombinedOutput(); err != nil {
		t.Fatalf("create owned D: junction: %s %v", output, err)
	}
	leaf := "h0-cache-must-not-exist-" + filepath.Base(directory)
	cache := filepath.Join(junction, leaf)
	command := exec.Command("pwsh", "-NoProfile", "-File", "replay.ps1", "-Binary", fixture, "-CacheRoot", cache)
	output, err := command.CombinedOutput()
	if err == nil || !strings.Contains(string(output), "CacheRoot target must stay on D:") {
		t.Fatalf("unexpected result: %s %v", output, err)
	}
	if _, err := os.Stat(filepath.Join(`C:\Windows`, leaf)); !os.IsNotExist(err) {
		t.Fatal("rejected junction target cache exists")
	}
}

func TestUnusedLegacyCachesDoNotRedirectFreshOutputs(t *testing.T) {
	fixture := nativeFixture(t)
	realGo, err := exec.LookPath("go")
	if err != nil {
		t.Fatal(err)
	}
	probeDirectory := t.TempDir()
	probeSource := filepath.Join(probeDirectory, "probe.go")
	probeExe := filepath.Join(probeDirectory, "go.exe")
	probeCode := `package main
import("encoding/json";"os";"strconv")
func main(){
 f,e:=os.Create(os.Getenv("H0_CACHE_PROBE_REPORT"));if e!=nil{os.Exit(95)}
 values:=map[string]string{};for _,key:=range []string{"GOMODCACHE","GOCACHE","GOPATH"}{values[key]=os.Getenv(key)}
 ancestor:=os.Getenv("H0_CACHE_PROBE_ANCESTOR");renameErr:=os.Rename(ancestor,ancestor+"-moved")
 values["RENAME_BLOCKED"]=strconv.FormatBool(renameErr!=nil);values["GOCACHEPROG"]=os.Getenv("GOCACHEPROG")
 if json.NewEncoder(f).Encode(values)!=nil{os.Exit(96)};if f.Close()!=nil{os.Exit(97)};os.Exit(17)
}
`
	if err := os.WriteFile(probeSource, []byte(probeCode), 0600); err != nil {
		t.Fatal(err)
	}
	if output, err := exec.Command(realGo, "build", "-mod=readonly", "-trimpath", "-o", probeExe, probeSource).CombinedOutput(); err != nil {
		t.Fatalf("compile owned cache probe: %s %v", output, err)
	}
	for _, child := range []string{"module-cache", "build-cache", "gopath"} {
		t.Run(child, func(t *testing.T) {
			cache := t.TempDir()
			junction := filepath.Join(cache, child)
			if child == "build-cache" {
				if err := os.WriteFile(junction, []byte("unused legacy file"), 0600); err != nil {
					t.Fatal(err)
				}
			} else {
				create := exec.Command("pwsh", "-NoProfile", "-Command", `$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:H0_TEST_JUNCTION -Target 'C:\Windows' | Out-Null`)
				create.Env = append(os.Environ(), "H0_TEST_JUNCTION="+junction)
				if output, err := create.CombinedOutput(); err != nil {
					t.Fatalf("create owned D: child junction: %s %v", output, err)
				}
			}
			report := filepath.Join(t.TempDir(), "probe.json")
			command := exec.Command("pwsh", "-NoProfile", "-File", "replay.ps1", "-Binary", fixture, "-CacheRoot", cache)
			command.Env = append(os.Environ(), "PATH="+probeDirectory+string(os.PathListSeparator)+os.Getenv("PATH"), "H0_CACHE_PROBE_REPORT="+report, "H0_CACHE_PROBE_ANCESTOR="+cache, "GOCACHEPROG="+probeExe)
			output, err := command.CombinedOutput()
			if err == nil || !strings.Contains(string(output), "Go telemetry configuration failed") {
				t.Fatalf("unexpected result: %s %v", output, err)
			}
			data, err := os.ReadFile(report)
			if err != nil {
				t.Fatal(err)
			}
			var values map[string]string
			if err := json.Unmarshal(data, &values); err != nil {
				t.Fatal(err)
			}
			if values["RENAME_BLOCKED"] != "true" || values["GOCACHEPROG"] != "" {
				t.Fatal("cache ancestor or external cache program was not isolated")
			}
			parent := ""
			for key, name := range map[string]string{"GOMODCACHE": "module-cache", "GOCACHE": "build-cache", "GOPATH": "gopath"} {
				relative, err := filepath.Rel(cache, values[key])
				parts := strings.Split(relative, string(os.PathSeparator))
				if err != nil || len(parts) != 2 || len(parts[0]) != 32 || parts[1] != name {
					t.Fatalf("cache did not use fresh GUID: %s=%s", key, values[key])
				}
				if parent != "" && parts[0] != parent {
					t.Fatal("cache roots do not share the invocation directory")
				}
				parent = parts[0]
			}
			if child == "build-cache" {
				got, err := os.ReadFile(junction)
				if err != nil || string(got) != "unused legacy file" {
					t.Fatal("legacy file changed")
				}
			} else {
				target, err := os.Readlink(junction)
				if err != nil || !strings.EqualFold(filepath.Clean(target), `C:\Windows`) {
					t.Fatal("legacy junction changed")
				}
			}
			if err := os.Rename(cache, cache+"-released"); err != nil {
				t.Fatal("cache anchor was not released")
			}
			if err := os.Rename(cache+"-released", cache); err != nil {
				t.Fatal(err)
			}
		})
	}
}

func TestNestedJunctionAncestorsOutsideDRejectedBeforeWriting(t *testing.T) {
	fixture := nativeFixture(t)
	directory := t.TempDir()
	redirect := filepath.Join(directory, "redirect")
	alias := filepath.Join(directory, "alias")
	create := exec.Command("pwsh", "-NoProfile", "-Command", `$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:H0_TEST_REDIRECT -Target 'C:\Windows' | Out-Null; New-Item -ItemType Junction -Path $env:H0_TEST_ALIAS -Target (Join-Path $env:H0_TEST_REDIRECT 'System32') | Out-Null`)
	create.Env = append(os.Environ(), "H0_TEST_REDIRECT="+redirect, "H0_TEST_ALIAS="+alias)
	if output, err := create.CombinedOutput(); err != nil {
		t.Fatalf("create owned nested D: junctions: %s %v", output, err)
	}
	cache := filepath.Join(alias, "h0-cache-must-not-exist-"+filepath.Base(directory))
	command := exec.Command("pwsh", "-NoProfile", "-File", "replay.ps1", "-Binary", fixture, "-CacheRoot", cache)
	output, err := command.CombinedOutput()
	if err == nil || !strings.Contains(string(output), "CacheRoot target must stay on D:") {
		t.Fatalf("unexpected result: %s %v", output, err)
	}
	if _, err := os.Stat(filepath.Join(`C:\Windows\System32`, filepath.Base(cache))); !os.IsNotExist(err) {
		t.Fatal("nested junction output exists")
	}
}

func TestMutablePathNegativeControl(t *testing.T) {
	source := nativeFixture(t)
	blob, err := os.ReadFile(source)
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(t.TempDir(), "mutable.exe")
	if err := os.WriteFile(path, blob, 0600); err != nil {
		t.Fatal(err)
	}
	hash := sha256.Sum256(blob)
	if hex.EncodeToString(hash[:]) != binarySHA {
		t.Fatal("negative-control verification failed")
	}
	var first report
	if err := sessionTrial(&first, 1, []string{"first"}, path); err != nil {
		t.Fatal(err)
	}
	replacement, err := os.ReadFile(os.Args[0])
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, replacement, 0600); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(t.TempDir(), "replacement.txt")
	t.Setenv("H0_REPLAY_TEST_SHADOW", marker)
	var second report
	if err := sessionTrial(&second, 2, []string{"second"}, path, "--h0-owned-shadow"); err == nil {
		t.Fatal("mutable-path replacement unexpectedly spoke MCP")
	}
	if got, err := os.ReadFile(marker); err != nil || string(got) != "owned replacement executed" {
		t.Fatalf("replacement was not observed: %q %v", got, err)
	}
}

func TestExtensionlessPathRejectedBeforeStaging(t *testing.T) {
	if _, err := stageNative(filepath.Join(t.TempDir(), "extensionless")); err == nil || !strings.Contains(err.Error(), "explicit .exe path") {
		t.Fatalf("unexpected result: %v", err)
	}
}

func TestOversizedImageRejected(t *testing.T) {
	path := filepath.Join(t.TempDir(), "oversized.exe")
	if err := os.WriteFile(path, make([]byte, 49153), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := stageNative(path); err == nil || !strings.Contains(err.Error(), "size mismatch") {
		t.Fatalf("unexpected result: %v", err)
	}
}

func TestOutsideDTempFallsBackToD(t *testing.T) {
	fixture := nativeFixture(t)
	t.Setenv("TEMP", `C:\not-used-h0-temp`)
	t.Setenv("TMP", `C:\not-used-h0-temp`)
	staged, err := stageNative(fixture)
	if err != nil {
		t.Fatal(err)
	}
	defer staged.Close()
	if !strings.EqualFold(filepath.VolumeName(staged.Path), "D:") {
		t.Fatal("staging did not stay on D:")
	}
}

func TestStagingIgnoresRetargetedTempAncestor(t *testing.T) {
	fixture := nativeFixture(t)
	directory := t.TempDir()
	ancestor := filepath.Join(directory, "mutable-temp")
	if err := os.Mkdir(ancestor, 0700); err != nil {
		t.Fatal(err)
	}
	t.Setenv("TEMP", ancestor)
	t.Setenv("TMP", ancestor)
	staged, err := stageNative(fixture)
	if err != nil {
		t.Fatal(err)
	}
	defer staged.Close()
	if staged.root == nil || !strings.EqualFold(filepath.Dir(filepath.Dir(staged.Path)), `D:\`) {
		t.Fatal("staging path still depends on mutable ancestors")
	}
	if err := os.Rename(ancestor, ancestor+"-old"); err != nil {
		t.Fatal(err)
	}
	create := exec.Command("pwsh", "-NoProfile", "-Command", `$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:H0_TEST_ANCESTOR -Target 'C:\Windows' | Out-Null`)
	create.Env = append(os.Environ(), "H0_TEST_ANCESTOR="+ancestor, "TEMP="+directory, "TMP="+directory)
	if output, err := create.CombinedOutput(); err != nil {
		t.Fatalf("retarget owned TEMP ancestor: %s %v", output, err)
	}
	t.Setenv("TEMP", directory)
	t.Setenv("TMP", directory)
	var result report
	if err := sessionTrial(&result, 1, []string{"held root"}, staged.Path); err != nil {
		t.Fatal(err)
	}
	if len(result.Comparisons) != 2 || result.PingChecks != 1 || result.Sessions[0]["native_exit_code"] != 0 {
		t.Fatal("retargeted TEMP changed protected session")
	}
}

func TestReportUsesExclusiveVerifiedStream(t *testing.T) {
	directory := t.TempDir()
	script := `
$ErrorActionPreference = 'Stop'
$ast = [Management.Automation.Language.Parser]::ParseFile((Join-Path $env:H0_REPORT_SOURCE 'replay.ps1'), [ref]$null, [ref]$null)
foreach ($name in @('Read-ReplayProcessBytes','Write-ProtectedReplayReport','Write-ExclusiveUtf8File')) {
    $function = $ast.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name }, $true)
    if ($null -eq $function) { throw 'Report function missing' }
    Invoke-Expression $function.Extent.Text
}
$report = Join-Path $env:H0_REPORT_TEST 'report.json'
$target = Join-Path $env:H0_REPORT_TEST 'owned-target.json'
[IO.File]::WriteAllText($target, 'preserve owned target')
New-Item -ItemType HardLink -Path $report -Target $target | Out-Null
# Reproduce the previous pathname writer following an existing hard link.
Set-Content -LiteralPath $report -Value 'old writer redirected' -NoNewline
if ([IO.File]::ReadAllText($target) -ne 'old writer redirected') { throw 'Old negative control did not redirect' }
[IO.File]::WriteAllText($target, 'preserve owned target')
$rejected = $false
try { Write-ProtectedReplayReport $report { throw 'Existing report producer ran' } local @{} } catch { $rejected = $true }
if (-not $rejected -or [IO.File]::ReadAllText($target) -ne 'preserve owned target') { throw 'Existing linked report was modified' }
Remove-Item -LiteralPath $report
$originalEncoding = [Console]::OutputEncoding
try {
[Console]::OutputEncoding = [Text.Encoding]::GetEncoding(949)
$legacy = (& $env:H0_REPORT_HELPER '--h0-owned-report-bytes') -join [Environment]::NewLine
$corrupted = $true
try { $corrupted = (($legacy | ConvertFrom-Json).unicode -ne '한글 😀') } catch {}
if (-not $corrupted) { throw 'Legacy encoding negative control did not reproduce corruption' }
$blocked = 0
$output = @(Write-ProtectedReplayReport $report {
    foreach ($action in @(
        { [IO.File]::WriteAllText($report, 'replacement') },
        { [IO.File]::Delete($report) },
        { [IO.File]::Move($report, $report + '.moved') }
    )) { try { & $action } catch { $script:blocked++ } }
    if ($script:blocked -ne 3) { throw 'Concurrent report substitution was possible' }
    Read-ReplayProcessBytes $env:H0_REPORT_HELPER @('--h0-owned-report-bytes')
} local @{})
if ($output.Count -ne 3 -or $output[0] -ne 'H0_GO_REPLAY_REPORT_BEGIN' -or $output[2] -ne 'H0_GO_REPLAY_REPORT_END') { throw 'Unexpected frame' }
$frame = $output[1] | ConvertFrom-Json
$bytes = [Convert]::FromBase64String($frame.result_utf8_base64)
if (([Text.UTF8Encoding]::new($false,$true).GetString($bytes) | ConvertFrom-Json).unicode -ne '한글 😀') { throw 'Raw byte capture corrupted Unicode under CP949' }
if ([Text.Encoding]::UTF8.GetString($bytes) -ne [IO.File]::ReadAllText($report)) { throw 'Published bytes differ from protected report' }
if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant() -ne $frame.result_sha256) { throw 'Frame checksum mismatch' }
# The retained convenience file is deliberately no longer protected after return.
[IO.File]::Move($report, $report + '.after')
$configuration = Join-Path $env:H0_REPORT_TEST 'reference-environment.json'
New-Item -ItemType HardLink -Path $configuration -Target $target | Out-Null
$rejected = $false
try { Write-ExclusiveUtf8File $configuration '{"GOOS":"windows"}' } catch { $rejected = $true }
if (-not $rejected -or [IO.File]::ReadAllText($target) -ne 'preserve owned target') { throw 'Configuration writer followed an existing hard link' }
Remove-Item -LiteralPath $configuration
$configurationText = '{"GOOS":"windows","note":"한글 😀"}'
Write-ExclusiveUtf8File $configuration $configurationText
if ([IO.File]::ReadAllText($configuration, [Text.UTF8Encoding]::new($false,$true)) -ne $configurationText) { throw 'Exclusive configuration bytes mismatch' }

if ([Console]::OutputEncoding.CodePage -ne 949) { throw 'Report capture changed caller console encoding' }
} finally { [Console]::OutputEncoding = $originalEncoding }
`
	command := exec.Command("pwsh", "-NoProfile", "-Command", script)
	source, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	command.Env = append(os.Environ(), "H0_REPORT_SOURCE="+source, "H0_REPORT_TEST="+directory, "H0_REPORT_HELPER="+os.Args[0])
	if output, err := command.CombinedOutput(); err != nil {
		t.Fatalf("report regression: %v\n%s", err, output)
	}
}

func TestFreshDirectoriesRejectExistingJunctions(t *testing.T) {
	directory := t.TempDir()
	script := `
$ErrorActionPreference = 'Stop'
$source = Get-Content -LiteralPath (Join-Path $env:H0_FRESH_SOURCE 'replay.ps1') -Raw -Encoding utf8
$ast = [Management.Automation.Language.Parser]::ParseInput($source, [ref]$null, [ref]$null)
$resolver = $ast.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Resolve-DestinationOnD' }, $true)
Invoke-Expression $resolver.Extent.Text
$start = $source.IndexOf('# Native calls are defined')
$end = $source.IndexOf('$CacheRoot = Resolve-DestinationOnD $CacheRoot')
Invoke-Expression $source.Substring($start, $end - $start)
# The prefix contains the native definitions and anchoring functions; the
# existing caller destination has already been checked by the public resolver.
$parent = Open-AnchoredPath $env:H0_FRESH_TEST $true
try {
    $target = Join-Path $parent 'existing-tree'
    New-Item -ItemType Directory -Path $target | Out-Null
    $marker = Join-Path $target 'preserve.txt'
    [IO.File]::WriteAllText($marker, 'existing cache preserved')
    foreach ($name in @('module-cache','build-cache','gopath')) {
        $alias = Join-Path $parent $name
        New-Item -ItemType Junction -Path $alias -Target $target | Out-Null
        # Reproduce the previous cache-child setup following the existing tree.
        $old = New-AnchoredDirectoryOnD $alias
        if ($old -ine $target) { throw 'Old same-drive reuse negative control did not reproduce' }
        $rejected = $false
        try { New-FreshAnchoredDirectoryOnD $parent $name | Out-Null } catch { $rejected = $true }
        if (-not $rejected -or [IO.File]::ReadAllText($marker) -ne 'existing cache preserved') { throw 'Existing junction cache was reused' }
        Remove-Item -LiteralPath $alias
    }
    $missingTarget = Join-Path $parent 'must-not-be-created'
    $dangling = Join-Path $parent 'dangling'
    $null = [IO.Directory]::CreateDirectory($missingTarget)
    New-Item -ItemType Junction -Path $dangling -Target $missingTarget | Out-Null
    [IO.Directory]::Delete($missingTarget)
    $rejected = $false
    try { New-FreshAnchoredDirectoryOnD $parent 'dangling' | Out-Null } catch { $rejected = $true }
    if (-not $rejected -or (Test-Path -LiteralPath $missingTarget)) { throw 'Dangling junction target was created' }
    Remove-Item -LiteralPath $dangling
    $rejected = $false
    try { New-FreshAnchoredDirectoryOnD $parent 'existing-tree' | Out-Null } catch { $rejected = $true }
    if (-not $rejected) { throw 'Existing ordinary directory was reused' }
    $fresh = New-FreshAnchoredDirectoryOnD $parent 'fresh'
    [IO.File]::WriteAllText((Join-Path $fresh 'owned.txt'), 'fresh child writable')
    $renameBlocked = $false
    try { [IO.Directory]::Move($fresh, $fresh + '-moved') } catch { $renameBlocked = $true }
    if (-not $renameBlocked) { throw 'Fresh directory was not locked atomically' }
} finally {
    for ($index = $pathHandles.Count - 1; $index -ge 0; $index--) { $null = $restoreNative::Close($pathHandles[$index]) }
}
`
	source, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	command := exec.Command("pwsh", "-NoProfile", "-Command", script)
	command.Env = append(os.Environ(), "H0_FRESH_SOURCE="+source, "H0_FRESH_TEST="+directory)
	if output, err := command.CombinedOutput(); err != nil {
		t.Fatalf("fresh directory regression: %v\n%s", err, output)
	}
}

func TestRedirectedGoUsesDefinitionWorkingDirectory(t *testing.T) {
	directory := t.TempDir()
	outside := filepath.Join(directory, "outside")
	definition := filepath.Join(directory, "definition")
	for _, path := range []string{outside, definition} {
		if err := os.Mkdir(path, 0700); err != nil {
			t.Fatal(err)
		}
	}
	source, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	script := `
$ErrorActionPreference = 'Stop'
$ast = [Management.Automation.Language.Parser]::ParseFile((Join-Path $env:H0_CWD_SOURCE 'replay.ps1'), [ref]$null, [ref]$null)
$function = $ast.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Read-ReplayProcessBytes' }, $true)
$definition = $function.Extent.Text
$helper = Join-Path $env:H0_CWD_DEFINITION 'helper.ps1'
Set-Content -LiteralPath $helper -Value $definition -Encoding utf8
. $helper
# Owned negative control reproduces the previous missing WorkingDirectory line.
$old = $definition.Replace('Read-ReplayProcessBytes', 'Read-OldProcessBytes').Replace('$start.WorkingDirectory = $PSScriptRoot', '')
$oldHelper = Join-Path $env:H0_CWD_DEFINITION 'old-helper.ps1'
Set-Content -LiteralPath $oldHelper -Value $old -Encoding utf8
. $oldHelper
Push-Location -LiteralPath $env:H0_CWD_DEFINITION
try {
    $before = [Text.Encoding]::UTF8.GetString((Read-OldProcessBytes $env:H0_CWD_HELPER @('--h0-owned-working-directory'))) | ConvertFrom-Json
    $after = [Text.Encoding]::UTF8.GetString((Read-ReplayProcessBytes $env:H0_CWD_HELPER @('--h0-owned-working-directory'))) | ConvertFrom-Json
    if ($before -ine $env:H0_CWD_OUTSIDE) { throw 'Old working-directory negative control did not reproduce' }
    if ($after -ine $env:H0_CWD_DEFINITION) { throw 'Redirected process did not use definition directory' }
} finally { Pop-Location }
`
	command := exec.Command("pwsh", "-NoProfile", "-Command", script)
	command.Dir = outside
	command.Env = append(os.Environ(), "H0_CWD_SOURCE="+source, "H0_CWD_DEFINITION="+definition, "H0_CWD_OUTSIDE="+outside, "H0_CWD_HELPER="+os.Args[0])
	if output, err := command.CombinedOutput(); err != nil {
		t.Fatalf("working-directory regression: %v\n%s", err, output)
	}
}
