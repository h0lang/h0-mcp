package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"flag"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
)

func TestMain(m *testing.M) {
	if strings.EqualFold(filepath.Base(os.Args[0]), "go.exe") && os.Getenv("H0_PORTABLE_PROBE_REPORT") != "" {
		values := map[string]string{"GOCACHE": os.Getenv("GOCACHE"), "TEMP": os.Getenv("TEMP"), "APPDATA": os.Getenv("APPDATA")}
		folder := filepath.Dir(filepath.Dir(os.Getenv("GOCACHE")))
		values["cache_rename_blocked"] = "false"
		if err := os.Rename(folder, folder+"-moved"); err != nil {
			values["cache_rename_blocked"] = "true"
		}
		data, _ := json.Marshal(values)
		if err := os.WriteFile(os.Getenv("H0_PORTABLE_PROBE_REPORT"), data, 0600); err != nil {
			os.Exit(96)
		}
		os.Exit(17)
	}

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
	fixture, stageErr := stageNative(nativeFixture(t), t.TempDir())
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
	staged, err := stageNative(source, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	directory := filepath.Dir(staged.Path)
	defer staged.Close()
	if staged.Path == source || len(staged.ancestors) < 2 {
		t.Fatal("image was not staged below an anchored selected folder")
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
	staged, err := stageNative(nativeFixture(t), t.TempDir())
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

func TestCacheRootFileRejectedWithoutMutation(t *testing.T) {
	fixture := nativeFixture(t)
	cache := filepath.Join(t.TempDir(), "owned-file")
	if err := os.WriteFile(cache, []byte("preserve"), 0600); err != nil {
		t.Fatal(err)
	}
	command := exec.Command("pwsh", "-NoProfile", "-File", "replay.ps1", "-Binary", fixture, "-CacheRoot", cache)
	output, err := command.CombinedOutput()
	if err == nil || !strings.Contains(string(output), "CacheRoot must be a directory") {
		t.Fatalf("%s %v", output, err)
	}
	if content, err := os.ReadFile(cache); err != nil || string(content) != "preserve" {
		t.Fatal("selected file changed")
	}
}

func TestSelectedJunctionResolvesToHeldTarget(t *testing.T) {
	fixture := nativeFixture(t)
	directory := t.TempDir()
	target := filepath.Join(directory, "real target")
	alias := filepath.Join(directory, "alias")
	if err := os.Mkdir(target, 0700); err != nil {
		t.Fatal(err)
	}
	command := exec.Command("pwsh", "-NoProfile", "-Command", `$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:H0_TEST_ALIAS -Target $env:H0_TEST_TARGET | Out-Null`)
	command.Env = append(os.Environ(), "H0_TEST_ALIAS="+alias, "H0_TEST_TARGET="+target)
	if output, err := command.CombinedOutput(); err != nil {
		t.Fatalf("%s %v", output, err)
	}
	staged, err := stageNative(fixture, filepath.Join(alias, "nested"))
	if err != nil {
		t.Fatal(err)
	}
	defer staged.Close()
	if !strings.HasPrefix(strings.ToLower(staged.Path), strings.ToLower(target+string(os.PathSeparator))) {
		t.Fatal("configured link was not resolved")
	}
	if err := os.Rename(target, target+"-moved"); err == nil {
		t.Fatal("resolved target was not anchored")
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
			ownedTarget := t.TempDir()
			if child == "build-cache" {
				if err := os.WriteFile(junction, []byte("unused legacy file"), 0600); err != nil {
					t.Fatal(err)
				}
			} else {
				create := exec.Command("pwsh", "-NoProfile", "-Command", `$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:H0_TEST_JUNCTION -Target $env:H0_TEST_TARGET | Out-Null`)
				create.Env = append(os.Environ(), "H0_TEST_JUNCTION="+junction, "H0_TEST_TARGET="+ownedTarget)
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
				if err != nil || !strings.EqualFold(filepath.Clean(target), ownedTarget) {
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

func TestNestedSelectedAncestorsRemainLockedAcrossSessions(t *testing.T) {
	fixture := nativeFixture(t)
	base := t.TempDir()
	selected := filepath.Join(base, "selected parent", "missing child", "workspace")
	staged, err := stageNative(fixture, selected)
	if err != nil {
		t.Fatal(err)
	}
	defer staged.Close()
	ancestors := []string{base, filepath.Join(base, "selected parent"), filepath.Join(base, "selected parent", "missing child"), selected, filepath.Dir(staged.Path)}
	if len(staged.ancestors) < len(ancestors) {
		t.Fatal("incomplete ancestor inventory")
	}
	for session := 1; session <= 2; session++ {
		for _, path := range ancestors {
			if err := os.Rename(path, path+"-moved"); err == nil {
				t.Fatalf("ancestor could be renamed: %s", path)
			}
		}
		var result report
		if err := sessionTrial(&result, session, []string{"nested protected path"}, staged.Path); err != nil {
			t.Fatal(err)
		}
		if len(result.Comparisons) != 2 || result.PingChecks != 1 || result.Sessions[0]["native_exit_code"] != 0 {
			t.Fatal("nested replay failed")
		}
	}
	staged.Close()
	for index := len(ancestors) - 1; index >= 0; index-- {
		path := ancestors[index]
		if err := os.Rename(path, path+"-moved"); err != nil {
			t.Fatal("ancestor handle not released", err)
		}
		if err := os.Rename(path+"-moved", path); err != nil {
			t.Fatal(err)
		}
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
	if _, err := stageNative(filepath.Join(t.TempDir(), "extensionless"), t.TempDir()); err == nil || !strings.Contains(err.Error(), "explicit .exe path") {
		t.Fatalf("unexpected result: %v", err)
	}
}

func TestOversizedImageRejected(t *testing.T) {
	path := filepath.Join(t.TempDir(), "oversized.exe")
	if err := os.WriteFile(path, make([]byte, 49153), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := stageNative(path, t.TempDir()); err == nil || !strings.Contains(err.Error(), "size mismatch") {
		t.Fatalf("unexpected result: %v", err)
	}
}

func TestSelectedRootOverridesInheritedTemp(t *testing.T) {
	fixture := nativeFixture(t)
	base := t.TempDir()
	selected := filepath.Join(base, "chosen")
	t.Setenv("TEMP", filepath.Join(base, "unused-temp"))
	t.Setenv("TMP", filepath.Join(base, "unused-temp"))
	staged, err := stageNative(fixture, selected)
	if err != nil {
		t.Fatal(err)
	}
	defer staged.Close()
	if filepath.Dir(filepath.Dir(staged.Path)) != selected {
		t.Fatal("staging ignored the selected root")
	}
	if _, err := os.Stat(filepath.Join(base, "unused-temp")); !os.IsNotExist(err) {
		t.Fatal("inherited temp was used")
	}
}

func TestExclusiveNativeDirectoryRejectsExistingEntries(t *testing.T) {
	directory := t.TempDir()
	_, handles, err := anchorDirectory(directory)
	if err != nil {
		t.Fatal(err)
	}
	defer func() {
		for index := len(handles) - 1; index >= 0; index-- {
			handles[index].Close()
		}
	}()
	parent := handles[len(handles)-1]
	existing := filepath.Join(directory, "existing")
	first, err := createLockedDirectory(parent, "existing", existing)
	if err != nil {
		t.Fatal(err)
	}
	first.Close()
	if next, err := createLockedDirectory(parent, "existing", existing); err == nil {
		next.Close()
		t.Fatal("existing directory reused")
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
$resolver = $ast.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Resolve-DirectoryDestination' }, $true)
Invoke-Expression $resolver.Extent.Text
$start = $source.IndexOf('# Native calls are defined')
$end = $source.IndexOf('$cacheProvider = $null')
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
        $old = New-AnchoredDirectory (Resolve-DirectoryDestination $alias)
        if ($old -ine $target) { throw 'Old same-drive reuse negative control did not reproduce' }
        $rejected = $false
        try { New-FreshAnchoredDirectory $parent $name | Out-Null } catch { $rejected = $true }
        if (-not $rejected -or [IO.File]::ReadAllText($marker) -ne 'existing cache preserved') { throw 'Existing junction cache was reused' }
        Remove-Item -LiteralPath $alias
    }
    $missingTarget = Join-Path $parent 'must-not-be-created'
    $dangling = Join-Path $parent 'dangling'
    $null = [IO.Directory]::CreateDirectory($missingTarget)
    New-Item -ItemType Junction -Path $dangling -Target $missingTarget | Out-Null
    [IO.Directory]::Delete($missingTarget)
    $rejected = $false
    try { New-FreshAnchoredDirectory $parent 'dangling' | Out-Null } catch { $rejected = $true }
    if (-not $rejected -or (Test-Path -LiteralPath $missingTarget)) { throw 'Dangling junction target was created' }
    Remove-Item -LiteralPath $dangling
    $rejected = $false
    try { New-FreshAnchoredDirectory $parent 'existing-tree' | Out-Null } catch { $rejected = $true }
    if (-not $rejected) { throw 'Existing ordinary directory was reused' }
    $fresh = New-FreshAnchoredDirectory $parent 'fresh'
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

// The actual launcher reaches its first isolated Go command from an unrelated
// cwd. An owned exit17 helper records destinations and exercises failure cleanup.
func TestScriptDefaultAndRelativeCacheFromOutsideDirectory(t *testing.T) {
	fixture := nativeFixture(t)
	directory := t.TempDir()
	definition := filepath.Join(directory, "script folder")
	outside := filepath.Join(directory, "outside cwd")
	probe := filepath.Join(directory, "probe")
	for _, path := range []string{definition, outside, probe} {
		if err := os.Mkdir(path, 0700); err != nil {
			t.Fatal(err)
		}
	}
	script, err := os.ReadFile("replay.ps1")
	if err != nil {
		t.Fatal(err)
	}
	scriptPath := filepath.Join(definition, "replay.ps1")
	if err := os.WriteFile(scriptPath, script, 0600); err != nil {
		t.Fatal(err)
	}
	executable, err := os.ReadFile(os.Args[0])
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(probe, "go.exe"), executable, 0600); err != nil {
		t.Fatal(err)
	}
	for _, mode := range []string{"default", "relative"} {
		t.Run(mode, func(t *testing.T) {
			expected := filepath.Join(definition, ".h0-go-sdk-replay-cache")
			args := []string{"-NoProfile", "-File", scriptPath, "-Binary", fixture}
			if mode == "relative" {
				args = append(args, "-CacheRoot", filepath.Join("chosen cache", "nested"))
				expected = filepath.Join(outside, "chosen cache", "nested")
			}
			reportPath := filepath.Join(directory, mode+".json")
			command := exec.Command("pwsh", args...)
			command.Dir = outside
			command.Env = append(os.Environ(), "PATH="+probe+string(os.PathListSeparator)+os.Getenv("PATH"), "H0_PORTABLE_PROBE_REPORT="+reportPath)
			output, err := command.CombinedOutput()
			if err == nil || !strings.Contains(string(output), "Go telemetry configuration failed") {
				t.Fatalf("%s %v", output, err)
			}
			data, err := os.ReadFile(reportPath)
			if err != nil {
				t.Fatal(err)
			}
			var values map[string]string
			if err := json.Unmarshal(data, &values); err != nil {
				t.Fatal(err)
			}
			for _, key := range []string{"GOCACHE", "TEMP", "APPDATA"} {
				relative, err := filepath.Rel(expected, values[key])
				if err != nil || strings.HasPrefix(relative, "..") || filepath.IsAbs(relative) {
					t.Fatalf("%s escaped selected folder: %s", key, values[key])
				}
			}
			if values["cache_rename_blocked"] != "true" {
				t.Fatal("selected folder was not held")
			}
			if err := os.Rename(expected, expected+"-released"); err != nil {
				t.Fatal("failure did not release folder", err)
			}
			if err := os.Rename(expected+"-released", expected); err != nil {
				t.Fatal(err)
			}
		})
	}
}

func TestNonFilesystemCacheRejectedBeforeOutputs(t *testing.T) {
	fixture := nativeFixture(t)
	outside := t.TempDir()
	command := exec.Command("pwsh", "-NoProfile", "-File", "replay.ps1", "-Binary", fixture, "-CacheRoot", `HKCU:\Software`)
	// Use an absolute script because the process cwd intentionally differs.
	source, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	command.Args[3] = filepath.Join(source, "replay.ps1")
	command.Dir = outside
	output, err := command.CombinedOutput()
	if err == nil || !strings.Contains(string(output), "CacheRoot must use the FileSystem provider") {
		t.Fatalf("%s %v", output, err)
	}
	entries, err := os.ReadDir(outside)
	if err != nil || len(entries) != 0 {
		t.Fatal("provider rejection created output", err)
	}
}

func TestTraverseOnlyAncestorPreservesLocks(t *testing.T) {
	fixture := nativeFixture(t)
	directory := t.TempDir()
	restricted := filepath.Join(directory, "traverse parent")
	selected := filepath.Join(restricted, "writable child")
	if err := os.MkdirAll(selected, 0700); err != nil {
		t.Fatal(err)
	}
	// This explicit deny affects only the owned parent, not its child. Preserve
	// and restore its original descriptor before testing cleanup enumerates it.
	alias := filepath.Join(restricted, "workspace link")
	link := exec.Command("pwsh", "-NoProfile", "-Command", `$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:H0_ACL_ALIAS -Target $env:H0_ACL_TARGET | Out-Null`)
	link.Env = append(os.Environ(), "H0_ACL_ALIAS="+alias, "H0_ACL_TARGET="+selected)
	if output, err := link.CombinedOutput(); err != nil {
		t.Fatalf("owned ACL junction: %s %v", output, err)
	}
	restore := filepath.Join(directory, "original-acl.xml")
	setup := exec.Command("pwsh", "-NoProfile", "-Command", `$ErrorActionPreference='Stop'; $path=$env:H0_ACL_PARENT; Get-Acl -LiteralPath $path | Export-Clixml -LiteralPath $env:H0_ACL_SAVED; $acl=Get-Acl -LiteralPath $path; $sid=[Security.Principal.WindowsIdentity]::GetCurrent().User; $deny=[Security.AccessControl.FileSystemAccessRule]::new($sid,[Security.AccessControl.FileSystemRights]::ListDirectory,[Security.AccessControl.AccessControlType]::Deny); $acl.AddAccessRule($deny); Set-Acl -LiteralPath $path -AclObject $acl`)
	setup.Env = append(os.Environ(), "H0_ACL_PARENT="+restricted, "H0_ACL_SAVED="+restore)
	if output, err := setup.CombinedOutput(); err != nil {
		t.Fatalf("set owned ACL: %s %v", output, err)
	}
	defer func() {
		command := exec.Command("pwsh", "-NoProfile", "-Command", `$ErrorActionPreference='Stop'; Set-Acl -LiteralPath $env:H0_ACL_PARENT -AclObject (Import-Clixml -LiteralPath $env:H0_ACL_SAVED)`)
		command.Env = setup.Env
		if output, err := command.CombinedOutput(); err != nil {
			t.Errorf("restore owned ACL: %s %v", output, err)
		}
	}()
	// Real old-access negative: listing is denied while the child remains writable.
	name, err := syscall.UTF16PtrFromString(extendedWindowsPath(restricted))
	if err != nil {
		t.Fatal(err)
	}
	old, oldErr := syscall.CreateFile(name, syscall.GENERIC_READ, syscall.FILE_SHARE_READ, nil, syscall.OPEN_EXISTING, syscall.FILE_FLAG_BACKUP_SEMANTICS, 0)
	if oldErr == nil {
		syscall.CloseHandle(old)
		t.Fatal("old GENERIC_READ negative did not fail")
	}
	staged, err := stageNative(fixture, alias)
	if err != nil {
		t.Fatal(err)
	}
	for session := 1; session <= 2; session++ {
		if err := os.Rename(restricted, restricted+"-moved"); err == nil {
			t.Fatal("traverse-only anchor allowed rename")
		}
		var result report
		if err := sessionTrial(&result, session, []string{"traverse-only ancestor"}, staged.Path); err != nil {
			staged.Close()
			t.Fatal(err)
		}
	}
	staged.Close()
	// Probe actual PowerShell anchoring from the script prefix without invoking Go.
	source, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	probe := exec.Command("pwsh", "-NoProfile", "-Command", `$ErrorActionPreference='Stop'; $source=Get-Content -LiteralPath (Join-Path $env:H0_ACL_SOURCE 'replay.ps1') -Raw -Encoding utf8; $ast=[Management.Automation.Language.Parser]::ParseInput($source,[ref]$null,[ref]$null); $resolver=$ast.Find({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Resolve-DirectoryDestination'},$true); Invoke-Expression $resolver.Extent.Text; $start=$source.IndexOf('# Native calls are defined'); $end=$source.IndexOf('$cacheProvider = $null'); Invoke-Expression $source.Substring($start,$end-$start); try { $folder=New-AnchoredDirectory (Resolve-DirectoryDestination (Join-Path $env:H0_ACL_SELECTED 'new child')); $blocked=$false; try{[IO.Directory]::Move($env:H0_ACL_PARENT,$env:H0_ACL_PARENT+'-moved')}catch{$blocked=$true}; if(-not $blocked){throw 'PowerShell ancestor was not anchored'}; [IO.File]::WriteAllText((Join-Path $folder 'writable.txt'),'owned') } finally {for($index=$pathHandles.Count-1;$index -ge 0;$index--){$null=$restoreNative::Close($pathHandles[$index])}}`)
	probe.Env = append(setup.Env, "H0_ACL_SOURCE="+source, "H0_ACL_SELECTED="+alias)
	if output, err := probe.CombinedOutput(); err != nil {
		t.Fatalf("traverse-only launcher probe: %s %v", output, err)
	}
	extended := exec.Command(probe.Path, probe.Args[1:]...)
	extended.Env = append(setup.Env, "H0_ACL_SOURCE="+source, "H0_ACL_SELECTED="+extendedWindowsPath(alias))
	if output, err := extended.CombinedOutput(); err != nil {
		t.Fatalf("extended selected path probe: %s %v", output, err)
	}
	if err := os.Rename(restricted, restricted+"-released"); err != nil {
		t.Fatal("traverse-only anchor not released", err)
	}
	if err := os.Rename(restricted+"-released", restricted); err != nil {
		t.Fatal(err)
	}
}

func TestSemicolonCacheRootRejectedBeforeOutputs(t *testing.T) {
	fixture := nativeFixture(t)
	directory := t.TempDir()
	literal := filepath.Join(directory, "cache;entry", "nested")
	// Real Go negative: Windows treats a semicolon as the GOPATH list separator,
	// making the second part relative even though the Windows folder is legal.
	command := exec.Command("go", "list", "-mod=readonly", ".")
	command.Env = append(os.Environ(), "GOPATH="+filepath.Join(directory, "cache;entry", "gopath"))
	if output, err := command.CombinedOutput(); err == nil || !strings.Contains(string(output), "GOPATH entry is relative") {
		t.Fatalf("Go path-list negative did not reproduce: %s %v", output, err)
	}
	target := filepath.Join(directory, "real;target")
	alias := filepath.Join(directory, "clean-alias")
	if err := os.Mkdir(target, 0700); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(target, "preserve.txt")
	if err := os.WriteFile(marker, []byte("owned marker"), 0600); err != nil {
		t.Fatal(err)
	}
	create := exec.Command("pwsh", "-NoProfile", "-Command", `$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:H0_LIST_ALIAS -Target $env:H0_LIST_TARGET | Out-Null`)
	create.Env = append(os.Environ(), "H0_LIST_ALIAS="+alias, "H0_LIST_TARGET="+target)
	if output, err := create.CombinedOutput(); err != nil {
		t.Fatalf("owned semicolon junction: %s %v", output, err)
	}
	for _, cache := range []string{literal, filepath.Join(alias, "new child")} {
		command := exec.Command("pwsh", "-NoProfile", "-File", "replay.ps1", "-Binary", fixture, "-CacheRoot", cache)
		if output, err := command.CombinedOutput(); err == nil || !strings.Contains(string(output), "CacheRoot cannot contain a semicolon") {
			t.Fatalf("%s %v", output, err)
		}
	}
	if _, err := os.Stat(filepath.Dir(literal)); !os.IsNotExist(err) {
		t.Fatal("rejected literal created output")
	}
	if entries, err := os.ReadDir(target); err != nil || len(entries) != 1 || entries[0].Name() != "preserve.txt" {
		t.Fatal("rejected resolved target created output", err)
	}
	if data, err := os.ReadFile(marker); err != nil || string(data) != "owned marker" {
		t.Fatal("target marker changed")
	}
}

func TestCheckedRootRejectsJunctionInsertedAfterPreflight(t *testing.T) {
	directory := t.TempDir()
	source, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	script := `
$ErrorActionPreference='Stop'
$source=Get-Content -LiteralPath (Join-Path $env:H0_RACE_SOURCE 'replay.ps1') -Raw -Encoding utf8
$ast=[Management.Automation.Language.Parser]::ParseInput($source,[ref]$null,[ref]$null)
$resolver=$ast.Find({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Resolve-DirectoryDestination'},$true)
Invoke-Expression $resolver.Extent.Text
$start=$source.IndexOf('# Native calls are defined');$end=$source.IndexOf('$cacheProvider = $null')
Invoke-Expression $source.Substring($start,$end-$start)
$missing=Join-Path $env:H0_RACE_TEST 'missing'
$target=Join-Path $env:H0_RACE_TEST 'redirect;target'
New-Item -ItemType Directory -Path $target | Out-Null
$marker=Join-Path $target 'preserve.txt';[IO.File]::WriteAllText($marker,'owned marker')
# Resolve and validate while the component is still missing.
$checked=Resolve-DirectoryDestination (Join-Path $missing 'must-not-create')
Assert-GoCachePath $checked
New-Item -ItemType Junction -Path $missing -Target $target | Out-Null
# Real old-control resolution follows the newly inserted junction after the
# earlier check, producing the incompatible Go path that bypassed preflight.
$old=Resolve-DirectoryDestination $checked
if($old -notlike '*;*' -or $old -ine (Join-Path $target 'must-not-create')){throw 'Old late-resolution negative did not reproduce'}
$rejected=$false
try { New-AnchoredDirectory $checked | Out-Null } catch { $rejected=$true }
try {
 if(-not $rejected){throw 'Checked root followed a late junction'}
 if(Test-Path -LiteralPath (Join-Path $target 'must-not-create')){throw 'Late target received output'}
 if([IO.File]::ReadAllText($marker) -ne 'owned marker'){throw 'Late target marker changed'}
} finally {for($index=$pathHandles.Count-1;$index -ge 0;$index--){$null=$restoreNative::Close($pathHandles[$index])}}
`
	command := exec.Command("pwsh", "-NoProfile", "-Command", script)
	command.Env = append(os.Environ(), "H0_RACE_SOURCE="+source, "H0_RACE_TEST="+directory)
	if output, err := command.CombinedOutput(); err != nil {
		t.Fatalf("checked-root race regression: %s %v", output, err)
	}
}

func TestLegacySinglePathAndWorkRootOptionCLI(t *testing.T) {
	fixture := nativeFixture(t)
	clientDirectory := t.TempDir()
	nativeDirectory := t.TempDir()
	client := filepath.Join(clientDirectory, "trial.exe")
	blob, err := os.ReadFile(fixture)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(nativeDirectory, "-h0-mcp.exe"), blob, 0600); err != nil {
		t.Fatal(err)
	}
	// Real old-parser control: it consumes the legacy filename as a flag.
	old := flag.NewFlagSet("old", flag.ContinueOnError)
	old.SetOutput(io.Discard)
	old.String("work-root", "", "")
	if err := old.Parse([]string{"-h0-mcp.exe"}); err == nil || !strings.Contains(err.Error(), "flag provided but not defined") {
		t.Fatal("old parser negative did not reproduce", err)
	}
	if output, err := exec.Command("go", "build", "-mod=readonly", "-trimpath", "-o", client, ".").CombinedOutput(); err != nil {
		t.Fatalf("compile real SDK client: %s %v", output, err)
	}
	for _, mode := range []string{"legacy", "work-root"} {
		t.Run(mode, func(t *testing.T) {
			args := []string{"-h0-mcp.exe"}
			root := filepath.Join(clientDirectory, ".h0-go-sdk-replay-cache")
			if mode == "work-root" {
				root = filepath.Join(nativeDirectory, "selected root")
				args = []string{"--work-root", root, "-h0-mcp.exe"}
			}
			command := exec.Command(client, args...)
			command.Dir = nativeDirectory
			output, err := command.CombinedOutput()
			if err != nil {
				t.Fatalf("real CLI %s: %s %v", mode, output, err)
			}
			var result report
			if err := json.Unmarshal(output, &result); err != nil {
				t.Fatal(err)
			}
			if !result.Passed || len(result.Comparisons) != 24 || result.PingChecks != 12 || len(result.Sessions) != 2 {
				t.Fatalf("incomplete CLI result: %+v", result)
			}
			for _, session := range result.Sessions {
				if session["native_exited"] != true || session["native_exit_code"] != float64(0) {
					t.Fatal("CLI native child exit missing", session)
				}
			}
			files, err := filepath.Glob(filepath.Join(root, "h0-native-*", "h0-mcp.exe"))
			if err != nil || len(files) == 0 {
				t.Fatal("CLI ignored staging folder", err)
			}
		})
	}
}
