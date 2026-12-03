#requires -Version 7.4
param(
    [Parameter(Mandatory = $true)][string]$Binary,
    [string]$CacheRoot = (Join-Path $PSScriptRoot '.h0-go-sdk-replay-cache'),
    [ValidatePattern('^(local|[0-9a-f]{40})$')][string]$SourceRevision = 'local'
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (-not $IsWindows -or [IntPtr]::Size -ne 8) { throw '64-bit Windows PowerShell is required' }
function Read-ReplayProcessBytes([string]$Executable, [string[]]$Arguments) {
    $start = [Diagnostics.ProcessStartInfo]::new($Executable)
    $start.UseShellExecute = $false
    $start.WorkingDirectory = $PSScriptRoot
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardErrorEncoding = [Text.UTF8Encoding]::new($false, $true)
    foreach ($argument in $Arguments) { $start.ArgumentList.Add($argument) }
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $start
    $output = [IO.MemoryStream]::new()
    try {
        if (-not $process.Start()) { throw 'Replay process did not start' }
        $errors = $process.StandardError.ReadToEndAsync()
        $process.StandardOutput.BaseStream.CopyTo($output)
        $process.WaitForExit()
        $diagnostic = $errors.GetAwaiter().GetResult()
        if ($process.ExitCode -ne 0) { throw "Replay command failed: $diagnostic" }
        return ,$output.ToArray()
    } finally { $output.Dispose(); $process.Dispose() }
}
function Write-ExclusiveUtf8File([string]$Path, [string]$Text) {
    $stream = [IO.FileStream]::new($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try {
        $bytes = [Text.UTF8Encoding]::new($false, $true).GetBytes($Text)
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush($true)
    } finally { $stream.Dispose() }
}
function Write-ProtectedReplayReport([string]$Path, [scriptblock]$Produce, [string]$Revision, [hashtable]$SourceHashes) {
    # CreateNew refuses existing files, hard links and reparse points. The caller
    # holds every containing directory; the stream denies write/delete sharing.
    $stream = [IO.FileStream]::new($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::ReadWrite, [IO.FileShare]::Read)
    try {
        [byte[]]$bytes = & $Produce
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
        $result = [Text.UTF8Encoding]::new($false, $true).GetString($verified) | ConvertFrom-Json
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
function Resolve-DirectoryDestination([string]$Path) {
    $current = [IO.Path]::GetFullPath($Path)
    if (-not [IO.Path]::IsPathFullyQualified($current)) { throw 'CacheRoot requires an absolute Windows filesystem path' }
    $missing = [Collections.Generic.List[string]]::new()
    while (-not (Test-Path -LiteralPath $current)) {
        $parent = [IO.Path]::GetDirectoryName($current.TrimEnd([char]92))
        if ([string]::IsNullOrEmpty($parent) -or $parent -eq $current) { throw 'CacheRoot has no accessible existing ancestor' }
        $missing.Add([IO.Path]::GetFileName($current.TrimEnd([char]92)))
        $current = $parent
    }
    if (-not (Get-Item -LiteralPath $current -Force).PSIsContainer) { throw 'CacheRoot must be a directory' }
    # Follow configured links through an existing handle without listing its
    # parent. The resolved path is then walked with held, reparse-rejecting locks.
    $nativePath = if ($current.StartsWith('\\?\')) { $current } elseif ($current.StartsWith('\\')) { '\\?\UNC\' + $current.Substring(2) } else { '\\?\' + $current }
    $handle = $restoreNative::Open($nativePath, [uint32]1048736, [uint32]7, [IntPtr]::Zero, [uint32]3, [uint32]33554432, [IntPtr]::Zero)
    if ($handle.ToInt64() -eq -1) { throw "Could not resolve configured directory: $current" }
    $buffer = [IntPtr]::Zero
    try {
        $buffer = [Runtime.InteropServices.Marshal]::AllocHGlobal(8)
        if (-not $restoreNative::Info($handle, [uint32]9, $buffer, [uint32]8)) { throw 'Could not inspect configured directory' }
        if (([Runtime.InteropServices.Marshal]::ReadInt32($buffer) -band 16) -eq 0) { throw 'CacheRoot must be a directory' }
        $name = [Text.StringBuilder]::new(512)
        while ($true) {
            $length = $restoreNative::FinalName($handle, $name, [uint32]$name.Capacity, [uint32]0)
            if ($length -eq 0) { throw 'Could not resolve configured directory' }
            if ($length -lt $name.Capacity) { break }
            $name.Capacity = [int]$length + 1
        }
        $effective = $name.ToString()
        if ($effective.StartsWith('\\?\UNC\')) { $effective = '\\' + $effective.Substring(8) }
        elseif ($effective.StartsWith('\\?\')) { $effective = $effective.Substring(4) }
        if (-not [IO.Path]::IsPathFullyQualified($effective)) { throw 'Configured directory has no absolute Windows path' }
        for ($index = $missing.Count - 1; $index -ge 0; $index--) { $effective = Join-Path $effective $missing[$index] }
        return $effective
    } finally {
        if ($buffer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::FreeHGlobal($buffer) }
        $null = $restoreNative::Close($handle)
    }
}
# Native calls are defined in memory before any output or environment mutation.
$assemblyName = [Reflection.AssemblyName]::new('H0GoEnvironment' + [guid]::NewGuid().ToString('N'))
$assembly = [Reflection.Emit.AssemblyBuilder]::DefineDynamicAssembly($assemblyName, [Reflection.Emit.AssemblyBuilderAccess]::Run)
$module = $assembly.DefineDynamicModule('Native')
$typeBuilder = $module.DefineType('EnvironmentRestore', [Reflection.TypeAttributes]::Public -bor [Reflection.TypeAttributes]::Abstract -bor [Reflection.TypeAttributes]::Sealed)
function Add-NativeMethod([string]$Name, [string]$Entry, [type]$Return, [type[]]$Parameters, [string]$Library = 'kernel32.dll') {
    $method = $typeBuilder.DefinePInvokeMethod($Name, $Library, $Entry, [Reflection.MethodAttributes]::Public -bor [Reflection.MethodAttributes]::Static -bor [Reflection.MethodAttributes]::PinvokeImpl, [Reflection.CallingConventions]::Standard, $Return, $Parameters, [Runtime.InteropServices.CallingConvention]::Winapi, [Runtime.InteropServices.CharSet]::Unicode)
    $method.SetImplementationFlags($method.GetMethodImplementationFlags() -bor [Reflection.MethodImplAttributes]::PreserveSig)
}
Add-NativeMethod 'Set' 'SetEnvironmentVariableW' ([bool]) ([type[]]@([string], [string]))
Add-NativeMethod 'Open' 'CreateFileW' ([IntPtr]) ([type[]]@([string], [uint32], [uint32], [IntPtr], [uint32], [uint32], [IntPtr]))
Add-NativeMethod 'Close' 'CloseHandle' ([bool]) ([type[]]@([IntPtr]))
Add-NativeMethod 'Info' 'GetFileInformationByHandleEx' ([bool]) ([type[]]@([IntPtr], [uint32], [IntPtr], [uint32]))
Add-NativeMethod 'FinalName' 'GetFinalPathNameByHandleW' ([uint32]) ([type[]]@([IntPtr], [Text.StringBuilder], [uint32], [uint32]))
Add-NativeMethod 'CreateDirectory' 'NtCreateFile' ([int32]) ([type[]]@([IntPtr].MakeByRefType(), [uint32], [IntPtr], [IntPtr], [IntPtr], [uint32], [uint32], [uint32], [uint32], [IntPtr], [uint32])) 'ntdll.dll'
$restoreNative = $typeBuilder.CreateType()
$pathHandles = [Collections.Generic.List[IntPtr]]::new()
function Assert-GoCachePath([string]$Path) {
    if ($Path.IndexOf([IO.Path]::PathSeparator) -ge 0) { throw 'CacheRoot cannot contain a semicolon: Go interprets it as a GOPATH list separator' }
}
function Open-AnchoredPath([string]$Path, [bool]$Directory) {
    $flags = [uint32]2097280
    if ($Directory) { $flags = [uint32]35651584 }
    $nativePath = $Path
    if (-not $nativePath.StartsWith('\\?\')) {
        $nativePath = [IO.Path]::GetFullPath($nativePath)
        $nativePath = if ($nativePath.StartsWith('\\')) { '\\?\UNC\' + $nativePath.Substring(2) } else { '\\?\' + $nativePath }
    }
    $access = if ($Directory) { [uint32]1048736 } else { [uint32]2147483648 }
    $handle = $restoreNative::Open($nativePath, $access, [uint32]1, [IntPtr]::Zero, [uint32]3, $flags, [IntPtr]::Zero)
    if ($handle.ToInt64() -eq -1) { throw "Could not anchor path: $Path" }
    return Confirm-AnchoredHandle $Path $handle $Directory
}
function Confirm-AnchoredHandle([string]$Path, [IntPtr]$handle, [bool]$Directory) {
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
        if ($final.StartsWith('\\?\UNC\')) { $final = '\\' + $final.Substring(8) }
        elseif ($final.StartsWith('\\?\')) { $final = $final.Substring(4) }
        if (-not [IO.Path]::IsPathFullyQualified($final)) { throw 'Anchored path requires an absolute Windows filesystem path' }
        $pathHandles.Add($handle)
        return $final
    } catch {
        $null = $restoreNative::Close($handle)
        throw
    } finally {
        if ($buffer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::FreeHGlobal($buffer) }
    }
}
function New-AnchoredDirectory([string]$Path) {
    # The caller already resolved configured links. Never follow links again
    # after preflight: the walk must reject any newly introduced reparse point.
    $full = [IO.Path]::GetFullPath($Path)
    Assert-GoCachePath $full
    $root = [IO.Path]::GetPathRoot($full)
    $current = Open-AnchoredPath $root $true
    Assert-GoCachePath $current
    foreach ($part in $full.Substring($root.Length).Split([char[]]@([char]92, [char]47), [StringSplitOptions]::RemoveEmptyEntries)) {
        $candidate = Join-Path $current $part
        if (Test-Path -LiteralPath $candidate) { $current = Open-AnchoredPath $candidate $true }
        else { $current = New-FreshAnchoredDirectory $current $part }
        # Canonical names come from the held handle. Check before creating any
        # descendant, including if an existing short-name alias changed spelling.
        Assert-GoCachePath $current
    }
    return $current
}
function New-FreshAnchoredDirectory([string]$Parent, [string]$Name) {
    if ([string]::IsNullOrEmpty($Name) -or $Name -in @('.', '..') -or $Name.IndexOfAny([char[]]'\/:') -ge 0) { throw 'Invalid fresh directory name' }
    $full = [IO.Path]::GetFullPath((Join-Path $Parent $Name))
    # NtCreateFile FILE_CREATE atomically creates and returns the locked directory.
    # Every ancestor is already held. Existing directories and reparse points fail.
    $nativeName = if ($full.StartsWith('\\')) { '\??\UNC\' + $full.Substring(2) } else { '\??\' + $full }
    $length = [Text.Encoding]::Unicode.GetByteCount($nativeName)
    if ($length -gt 65532) { throw 'Fresh directory name is too long' }
    $text = [Runtime.InteropServices.Marshal]::StringToHGlobalUni($nativeName)
    $unicode = [Runtime.InteropServices.Marshal]::AllocHGlobal(16)
    $attributes = [Runtime.InteropServices.Marshal]::AllocHGlobal(48)
    $statusBlock = [Runtime.InteropServices.Marshal]::AllocHGlobal(16)
    try {
        foreach ($buffer in @(@($unicode,16), @($attributes,48), @($statusBlock,16))) {
            for ($offset = 0; $offset -lt $buffer[1]; $offset++) { [Runtime.InteropServices.Marshal]::WriteByte($buffer[0], $offset, 0) }
        }
        [Runtime.InteropServices.Marshal]::WriteInt16($unicode, 0, [int16]($(if ($length -gt 32767) { $length - 65536 } else { $length })))
        [Runtime.InteropServices.Marshal]::WriteInt16($unicode, 2, [int16]($(if ($length + 2 -gt 32767) { $length + 2 - 65536 } else { $length + 2 })))
        [Runtime.InteropServices.Marshal]::WriteIntPtr($unicode, 8, $text)
        [Runtime.InteropServices.Marshal]::WriteInt32($attributes, 0, 48)
        [Runtime.InteropServices.Marshal]::WriteIntPtr($attributes, 16, $unicode)
        [Runtime.InteropServices.Marshal]::WriteInt32($attributes, 24, 64)
        $handle = [IntPtr]::Zero
        $status = $restoreNative::CreateDirectory([ref]$handle, [uint32]1048736, $attributes, $statusBlock, [IntPtr]::Zero, [uint32]16, [uint32]1, [uint32]2, [uint32]2097185, [IntPtr]::Zero, [uint32]0)
        if ($status -lt 0) { throw "Exclusive fresh directory creation failed: $full ($status)" }
        if ([Runtime.InteropServices.Marshal]::ReadIntPtr($statusBlock, 8).ToInt64() -ne 2) {
            $null = $restoreNative::Close($handle)
            throw 'Fresh directory was not newly created'
        }
        return Confirm-AnchoredHandle $full $handle $true
    } finally {
        foreach ($buffer in @($statusBlock, $attributes, $unicode, $text)) { [Runtime.InteropServices.Marshal]::FreeHGlobal($buffer) }
    }
}
$cacheProvider = $null
$cacheDrive = $null
$cachePath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($CacheRoot, [ref]$cacheProvider, [ref]$cacheDrive)
if ($cacheProvider.Name -ne 'FileSystem') { throw 'CacheRoot must use the FileSystem provider' }
$CacheRoot = Resolve-DirectoryDestination $cachePath
Assert-GoCachePath $CacheRoot
$go = (Get-Command go -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$binaryPath = (Resolve-Path -LiteralPath $Binary -ErrorAction Stop).Path
if ((Get-Item -LiteralPath $binaryPath).Length -ne 49152) { throw 'Native binary size mismatch' }
if ((Get-FileHash -LiteralPath $binaryPath -Algorithm SHA256).Hash -ine '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1') { throw 'Native binary SHA-256 mismatch' }
try {
$cache = New-AnchoredDirectory $CacheRoot
$work = New-FreshAnchoredDirectory $cache ([guid]::NewGuid().ToString('N'))
$temporary = New-FreshAnchoredDirectory $work 'tmp'
$moduleCache = New-FreshAnchoredDirectory $work 'module-cache'
$buildCache = New-FreshAnchoredDirectory $work 'build-cache'
$goPath = New-FreshAnchoredDirectory $work 'gopath'
$appData = New-FreshAnchoredDirectory $work 'user-config'
$localAppData = New-FreshAnchoredDirectory $work 'user-local'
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
    $utf8 = [Text.UTF8Encoding]::new($false, $true)
    $telemetryDirectory = $utf8.GetString((Read-ReplayProcessBytes $go @('env', 'GOTELEMETRYDIR'))).Trim()
    $resolvedTelemetry = Resolve-DirectoryDestination $telemetryDirectory
    if (-not $resolvedTelemetry.StartsWith($appData.TrimEnd([char]92) + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Go telemetry directory escaped isolated configuration' }
    $telemetryMode = $utf8.GetString((Read-ReplayProcessBytes $go @('telemetry'))).Trim()
    if ($telemetryMode -ne 'off') { throw 'Go telemetry was not disabled in isolated configuration' }
    Write-Output "Go telemetry isolated: off; directory: $telemetryDirectory"
    & $go version
    if ($LASTEXITCODE -ne 0) { throw 'go version failed' }
    $effectiveGo = $utf8.GetString((Read-ReplayProcessBytes $go @('env', '-json', 'GOOS', 'GOARCH', 'GOAMD64', 'CGO_ENABLED', 'GOEXPERIMENT', 'GOFIPS140', 'GOPROXY', 'GOSUMDB', 'GOAUTH')))
    $effectiveGo = $effectiveGo | ConvertFrom-Json
    if ($effectiveGo.GOOS -ne 'windows' -or $effectiveGo.GOARCH -ne 'amd64' -or $effectiveGo.GOAMD64 -ne 'v1' -or $effectiveGo.CGO_ENABLED -ne '0' -or $effectiveGo.GOFIPS140 -ne 'off') { throw 'Reference Go target configuration mismatch' }
    Write-ExclusiveUtf8File (Join-Path $work 'go-reference-environment.json') ($effectiveGo | ConvertTo-Json)
    & $go mod download
    if ($LASTEXITCODE -ne 0) { throw 'Dependency download failed' }
    & $go mod verify
    if ($LASTEXITCODE -ne 0) { throw 'Dependency verification failed' }
    $env:H0_TEST_BINARY = $binaryPath
    & $go test -trimpath -count=1 -v .
    if ($LASTEXITCODE -ne 0) { throw 'Windows executable protection regressions failed' }
    # The trusted Go command owns compilation and execution in the fresh caches.
    # There is no launcher-owned executable pathname to reopen after a build.
    $resultFile = Join-Path $work 'trial-result.json'
    $sourceHashes = @{}
    foreach ($name in @('main.go', 'stage_windows.go', 'stage_other.go', 'stage_windows_test.go', 'go.mod', 'go.sum', 'replay.ps1', 'README.md')) {
        $sourceHashes[$name] = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $name) -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    Write-ProtectedReplayReport $resultFile {
        Read-ReplayProcessBytes $go @('run', '-mod=readonly', '-trimpath', '.', '--work-root', $work, $binaryPath)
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
