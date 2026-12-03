#requires -Version 7.4
param(
    [Parameter(Mandatory = $true)][string]$Binary,
    [string]$CacheRoot = 'D:\h0-go-sdk-replay-cache',
    [ValidatePattern('^(local|[0-9a-f]{40})$')][string]$SourceRevision = 'local'
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
function Write-ProtectedReplayReport([string]$Path, [scriptblock]$Produce, [string]$Revision, [hashtable]$SourceHashes) {
    # CreateNew refuses existing files, hard links and reparse points. The caller
    # holds every containing directory; the stream denies write/delete sharing.
    $stream = [IO.FileStream]::new($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::ReadWrite, [IO.FileShare]::Read)
    try {
        $json = (& $Produce) -join "`n"
        $bytes = [Text.UTF8Encoding]::new($false).GetBytes($json)
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush($true)
        $stream.Position = 0
        $verified = [byte[]]::new($stream.Length)
        $offset = 0
        while ($offset -lt $verified.Length) {
            $read = $stream.Read($verified, $offset, $verified.Length - $offset)
            if ($read -eq 0) { throw 'Report read ended early' }
            $offset += $read
        }
        $result = [Text.Encoding]::UTF8.GetString($verified) | ConvertFrom-Json
        if (-not $result.passed -or @($result.comparisons).Count -ne 24 -or $result.ping_checks -ne 12 -or @($result.sessions).Count -ne 2) { throw 'Replay result counts mismatch' }
        foreach ($session in $result.sessions) {
            if (-not $session.native_exited -or $session.native_exit_code -ne 0) { throw 'Native child exit was not verified' }
        }
        $frame = [ordered]@{
            schema = 'h0-go-sdk-replay-v1'; source_revision = $Revision
            source_sha256 = $SourceHashes
            result_sha256 = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($verified)).ToLowerInvariant()
            result_utf8_base64 = [Convert]::ToBase64String($verified)
        }
        # Publish the exact verified bytes before any report/path handle closes.
        Write-Output 'H0_GO_REPLAY_REPORT_BEGIN'
        Write-Output ($frame | ConvertTo-Json -Compress -Depth 5)
        Write-Output 'H0_GO_REPLAY_REPORT_END'
    } finally { $stream.Dispose() }
}
function Resolve-DestinationOnD([string]$Path, [int]$Depth = 0) {
    if ($Depth -gt 40) { throw 'CacheRoot link depth exceeded' }
    $full = [IO.Path]::GetFullPath($Path)
    if ([IO.Path]::GetPathRoot($full) -ine 'D:\') { throw 'CacheRoot must be on D:' }
    $effective = 'D:\'
    foreach ($part in $full.Substring(3).Split([char[]]@([char]92, [char]47), [StringSplitOptions]::RemoveEmptyEntries)) {
        $effective = Join-Path $effective $part
        if (Test-Path -LiteralPath $effective) {
            $item = Get-Item -LiteralPath $effective -Force
            if (-not $item.PSIsContainer) { throw 'CacheRoot must be a directory' }
            $target = $item.ResolveLinkTarget($true)
            if ($null -ne $target) {
                if ([IO.Path]::GetPathRoot($target.FullName) -ine 'D:\') { throw 'CacheRoot target must stay on D:' }
                $effective = Resolve-DestinationOnD $target.FullName ($Depth + 1)
            }
            if ([IO.Path]::GetPathRoot($effective) -ine 'D:\') { throw 'CacheRoot target must stay on D:' }
        }
    }
    return $effective
}
# Native calls are defined in memory before any output or environment mutation.
$assemblyName = [Reflection.AssemblyName]::new('H0GoEnvironment' + [guid]::NewGuid().ToString('N'))
$assembly = [Reflection.Emit.AssemblyBuilder]::DefineDynamicAssembly($assemblyName, [Reflection.Emit.AssemblyBuilderAccess]::Run)
$module = $assembly.DefineDynamicModule('Native')
$typeBuilder = $module.DefineType('EnvironmentRestore', [Reflection.TypeAttributes]::Public -bor [Reflection.TypeAttributes]::Abstract -bor [Reflection.TypeAttributes]::Sealed)
function Add-NativeMethod([string]$Name, [string]$Entry, [type]$Return, [type[]]$Parameters) {
    $method = $typeBuilder.DefinePInvokeMethod($Name, 'kernel32.dll', $Entry, [Reflection.MethodAttributes]::Public -bor [Reflection.MethodAttributes]::Static -bor [Reflection.MethodAttributes]::PinvokeImpl, [Reflection.CallingConventions]::Standard, $Return, $Parameters, [Runtime.InteropServices.CallingConvention]::Winapi, [Runtime.InteropServices.CharSet]::Unicode)
    $method.SetImplementationFlags($method.GetMethodImplementationFlags() -bor [Reflection.MethodImplAttributes]::PreserveSig)
}
Add-NativeMethod 'Set' 'SetEnvironmentVariableW' ([bool]) ([type[]]@([string], [string]))
Add-NativeMethod 'Open' 'CreateFileW' ([IntPtr]) ([type[]]@([string], [uint32], [uint32], [IntPtr], [uint32], [uint32], [IntPtr]))
Add-NativeMethod 'Close' 'CloseHandle' ([bool]) ([type[]]@([IntPtr]))
Add-NativeMethod 'Info' 'GetFileInformationByHandleEx' ([bool]) ([type[]]@([IntPtr], [uint32], [IntPtr], [uint32]))
Add-NativeMethod 'FinalName' 'GetFinalPathNameByHandleW' ([uint32]) ([type[]]@([IntPtr], [Text.StringBuilder], [uint32], [uint32]))
$restoreNative = $typeBuilder.CreateType()
$pathHandles = [Collections.Generic.List[IntPtr]]::new()
function Open-AnchoredPath([string]$Path, [bool]$Directory) {
    $flags = [uint32]2097280
    if ($Directory) { $flags = [uint32]35651584 }
    $nativePath = $Path
    if (-not $nativePath.StartsWith('\\?\')) { $nativePath = '\\?\' + [IO.Path]::GetFullPath($nativePath) }
    $handle = $restoreNative::Open($nativePath, [uint32]2147483648, [uint32]1, [IntPtr]::Zero, [uint32]3, $flags, [IntPtr]::Zero)
    if ($handle.ToInt64() -eq -1) { throw "Could not anchor path: $Path" }
    $buffer = [IntPtr]::Zero
    try {
        $buffer = [Runtime.InteropServices.Marshal]::AllocHGlobal(8)
        if (-not $restoreNative::Info($handle, [uint32]9, $buffer, [uint32]8)) { throw 'Could not inspect anchored path' }
        $attributes = [Runtime.InteropServices.Marshal]::ReadInt32($buffer)
        if (($attributes -band 1024) -ne 0 -or (($attributes -band 16) -ne 0) -ne $Directory) { throw 'Anchored paths must have the expected type without reparse points' }
        $name = [Text.StringBuilder]::new(512)
        while ($true) {
            $length = $restoreNative::FinalName($handle, $name, [uint32]$name.Capacity, [uint32]0)
            if ($length -eq 0) { throw 'Could not resolve anchored path' }
            if ($length -lt $name.Capacity) { break }
            $name.Capacity = [int]$length + 1
        }
        $final = $name.ToString()
        if ($final.StartsWith('\\?\')) { $final = $final.Substring(4) }
        if ([IO.Path]::GetPathRoot($final) -ine 'D:\') { throw 'Anchored path must resolve to D:' }
        $pathHandles.Add($handle)
        return $final
    } catch {
        $null = $restoreNative::Close($handle)
        throw
    } finally {
        if ($buffer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::FreeHGlobal($buffer) }
    }
}
function New-AnchoredDirectoryOnD([string]$Path) {
    $full = Resolve-DestinationOnD $Path
    $current = Open-AnchoredPath 'D:\' $true
    foreach ($part in $full.Substring(3).Split([char[]]@([char]92, [char]47), [StringSplitOptions]::RemoveEmptyEntries)) {
        $candidate = Join-Path $current $part
        if (-not (Test-Path -LiteralPath $candidate)) { $null = New-Item -ItemType Directory -Path $candidate }
        $current = Open-AnchoredPath $candidate $true
    }
    return $current
}
$CacheRoot = Resolve-DestinationOnD $CacheRoot
$go = (Get-Command go -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$binaryPath = (Resolve-Path -LiteralPath $Binary -ErrorAction Stop).Path
if ((Get-Item -LiteralPath $binaryPath).Length -ne 49152) { throw 'Native binary size mismatch' }
if ((Get-FileHash -LiteralPath $binaryPath -Algorithm SHA256).Hash -ine '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1') { throw 'Native binary SHA-256 mismatch' }
try {
$cache = New-AnchoredDirectoryOnD $CacheRoot
$work = New-AnchoredDirectoryOnD (Join-Path $cache ([guid]::NewGuid().ToString('N')))
$temporary = New-AnchoredDirectoryOnD (Join-Path $work 'tmp')
$moduleCache = New-AnchoredDirectoryOnD (Join-Path $work 'module-cache')
$buildCache = New-AnchoredDirectoryOnD (Join-Path $work 'build-cache')
$goPath = New-AnchoredDirectoryOnD (Join-Path $work 'gopath')
$appData = New-AnchoredDirectoryOnD (Join-Path $work 'user-config')
$localAppData = New-AnchoredDirectoryOnD (Join-Path $work 'user-local')
$referenceGoEnvironment = [ordered]@{
    GOOS = 'windows'; GOARCH = 'amd64'; GOAMD64 = 'v1'; CGO_ENABLED = '0'
    GOEXPERIMENT = ''; GODEBUG = ''; GOROOT = ''; GOFIPS140 = 'off'
    GOAUTH = 'off'; GOPROXY = 'https://proxy.golang.org'; GOSUMDB = 'sum.golang.org'
    GOPRIVATE = ''; GONOPROXY = ''; GONOSUMDB = ''; GOINSECURE = ''
}
$environmentNames = @('TEMP', 'TMP', 'GOTMPDIR', 'GOMODCACHE', 'GOCACHE', 'GOPATH', 'GOENV', 'GOWORK', 'GOFLAGS', 'GO111MODULE', 'GOTOOLCHAIN', 'GOTELEMETRY', 'H0_TEST_BINARY', 'APPDATA', 'LOCALAPPDATA', 'TEST_TELEMETRY_DIR', 'H0_REPLAY_TEST_NATIVE_WRAPPER', 'H0_REPLAY_TEST_SHADOW', 'GOCACHEPROG')
$environmentNames += @($referenceGoEnvironment.Keys)
$savedEnvironment = @{}
foreach ($name in $environmentNames) { $savedEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
$locationPushed = $false
try {
$env:TEMP = $temporary
$env:TMP = $env:TEMP
$env:GOTMPDIR = $env:TEMP
$env:GOMODCACHE = $moduleCache
$env:GOCACHE = $buildCache
$env:GOPATH = $goPath
$env:GOENV = 'off'
$env:GOWORK = 'off'
$env:GOFLAGS = ''
$env:GO111MODULE = 'on'
$env:GOTOOLCHAIN = 'local'
$env:APPDATA = $appData
$env:LOCALAPPDATA = $localAppData
Remove-Item -LiteralPath Env:TEST_TELEMETRY_DIR -ErrorAction SilentlyContinue
Remove-Item -LiteralPath Env:H0_REPLAY_TEST_NATIVE_WRAPPER -ErrorAction SilentlyContinue
Remove-Item -LiteralPath Env:H0_REPLAY_TEST_SHADOW -ErrorAction SilentlyContinue
Remove-Item -LiteralPath Env:GOCACHEPROG -ErrorAction SilentlyContinue
foreach ($name in $referenceGoEnvironment.Keys) {
    if ($referenceGoEnvironment[$name] -eq '') { Remove-Item -LiteralPath ("Env:" + $name) -ErrorAction SilentlyContinue }
    else { [Environment]::SetEnvironmentVariable($name, $referenceGoEnvironment[$name], 'Process') }
}
Push-Location -LiteralPath $PSScriptRoot
$locationPushed = $true
    & $go telemetry off
    if ($LASTEXITCODE -ne 0) { throw 'Go telemetry configuration failed' }
    $telemetryDirectory = & $go env GOTELEMETRYDIR
    if ($LASTEXITCODE -ne 0) { throw 'Go telemetry directory lookup failed' }
    $null = Resolve-DestinationOnD $telemetryDirectory
    $telemetryMode = & $go telemetry
    if ($LASTEXITCODE -ne 0 -or $telemetryMode -ne 'off') { throw 'Go telemetry was not disabled in isolated configuration' }
    Write-Output "Go telemetry isolated: off; directory: $telemetryDirectory"
    & $go version
    if ($LASTEXITCODE -ne 0) { throw 'go version failed' }
    $effectiveGo = (& $go env -json GOOS GOARCH GOAMD64 CGO_ENABLED GOEXPERIMENT GOFIPS140 GOPROXY GOSUMDB GOAUTH) -join "`n"
    if ($LASTEXITCODE -ne 0) { throw 'Reference Go configuration lookup failed' }
    $effectiveGo = $effectiveGo | ConvertFrom-Json
    if ($effectiveGo.GOOS -ne 'windows' -or $effectiveGo.GOARCH -ne 'amd64' -or $effectiveGo.GOAMD64 -ne 'v1' -or $effectiveGo.CGO_ENABLED -ne '0' -or $effectiveGo.GOFIPS140 -ne 'off') { throw 'Reference Go target configuration mismatch' }
    $effectiveGo | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $work 'go-reference-environment.json') -Encoding utf8
    & $go mod download
    if ($LASTEXITCODE -ne 0) { throw 'Dependency download failed' }
    & $go mod verify
    if ($LASTEXITCODE -ne 0) { throw 'Dependency verification failed' }
    $env:H0_TEST_BINARY = $binaryPath
    & $go test -trimpath -count=1 -v .
    if ($LASTEXITCODE -ne 0) { throw 'Windows executable protection regressions failed' }
    $executable = Join-Path $work 'trial.exe'
    & $go build -mod=readonly -trimpath -o $executable .
    if ($LASTEXITCODE -ne 0) { throw 'Go build failed' }
    $executable = Open-AnchoredPath $executable $false
    $resultFile = Join-Path $work 'trial-result.json'
    $sourceHashes = @{}
    foreach ($name in @('main.go', 'stage_windows.go', 'stage_other.go', 'stage_windows_test.go', 'go.mod', 'go.sum', 'replay.ps1', 'README.md')) {
        $sourceHashes[$name] = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $name) -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    Write-ProtectedReplayReport $resultFile {
        & $executable $binaryPath
        if ($LASTEXITCODE -ne 0) { throw 'Native replay failed' }
    } $SourceRevision $sourceHashes
    Write-Output "Replay passed: 24 reference comparisons, 12 pings, 2 native sessions. Result: $resultFile"
} finally {
    try {
        if ($locationPushed) { Pop-Location }
    } finally {
        foreach ($name in $environmentNames) {
            if ($null -eq $savedEnvironment[$name]) { Remove-Item -LiteralPath ("Env:" + $name) -ErrorAction SilentlyContinue }
            elseif (-not $restoreNative::Set($name, [string]$savedEnvironment[$name])) { throw "Could not restore caller environment variable: $name" }
        }
    }
}
} finally {
    for ($index = $pathHandles.Count - 1; $index -ge 0; $index--) { $null = $restoreNative::Close($pathHandles[$index]) }
}
