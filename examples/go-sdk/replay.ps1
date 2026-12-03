#requires -Version 7.4
param(
    [Parameter(Mandatory = $true)][string]$Binary,
    [string]$CacheRoot = 'D:\h0-go-sdk-replay-cache'
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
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
$CacheRoot = Resolve-DestinationOnD $CacheRoot
$go = (Get-Command go -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$binaryPath = (Resolve-Path -LiteralPath $Binary -ErrorAction Stop).Path
if ((Get-Item -LiteralPath $binaryPath).Length -ne 49152) { throw 'Native binary size mismatch' }
if ((Get-FileHash -LiteralPath $binaryPath -Algorithm SHA256).Hash -ine '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1') { throw 'Native binary SHA-256 mismatch' }
$cache = $CacheRoot
$work = Resolve-DestinationOnD (Join-Path $cache ([guid]::NewGuid().ToString('N')))
$temporary = Resolve-DestinationOnD (Join-Path $work 'tmp')
foreach ($legacyChild in @('module-cache', 'build-cache', 'gopath')) {
    $null = Resolve-DestinationOnD (Join-Path $cache $legacyChild)
}
$moduleCache = Resolve-DestinationOnD (Join-Path $work 'module-cache')
$buildCache = Resolve-DestinationOnD (Join-Path $work 'build-cache')
$goPath = Resolve-DestinationOnD (Join-Path $work 'gopath')
$appData = Resolve-DestinationOnD (Join-Path $work 'user-config')
$localAppData = Resolve-DestinationOnD (Join-Path $work 'user-local')
$null = New-Item -ItemType Directory -Force -Path $cache, $work, $temporary, $moduleCache, $buildCache, $goPath, $appData, $localAppData
# Define a two-string Win32 call entirely in memory. Unlike the .NET 8
# convenience API, it preserves a present value that is explicitly empty.
$assemblyName = [Reflection.AssemblyName]::new('H0GoEnvironment' + [guid]::NewGuid().ToString('N'))
$assembly = [Reflection.Emit.AssemblyBuilder]::DefineDynamicAssembly($assemblyName, [Reflection.Emit.AssemblyBuilderAccess]::Run)
$module = $assembly.DefineDynamicModule('Native')
$typeBuilder = $module.DefineType('EnvironmentRestore', [Reflection.TypeAttributes]::Public -bor [Reflection.TypeAttributes]::Abstract -bor [Reflection.TypeAttributes]::Sealed)
$method = $typeBuilder.DefinePInvokeMethod('Set', 'kernel32.dll', 'SetEnvironmentVariableW', [Reflection.MethodAttributes]::Public -bor [Reflection.MethodAttributes]::Static -bor [Reflection.MethodAttributes]::PinvokeImpl, [Reflection.CallingConventions]::Standard, [bool], [type[]]@([string], [string]), [Runtime.InteropServices.CallingConvention]::Winapi, [Runtime.InteropServices.CharSet]::Unicode)
$method.SetImplementationFlags($method.GetMethodImplementationFlags() -bor [Reflection.MethodImplAttributes]::PreserveSig)
$restoreNative = $typeBuilder.CreateType()
$environmentNames = @('TEMP', 'TMP', 'GOTMPDIR', 'GOMODCACHE', 'GOCACHE', 'GOPATH', 'GOENV', 'GOWORK', 'GOFLAGS', 'GO111MODULE', 'GOTOOLCHAIN', 'GOTELEMETRY', 'H0_TEST_BINARY', 'APPDATA', 'LOCALAPPDATA', 'TEST_TELEMETRY_DIR', 'H0_REPLAY_TEST_NATIVE_WRAPPER', 'H0_REPLAY_TEST_SHADOW')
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
    & $go mod download
    if ($LASTEXITCODE -ne 0) { throw 'Dependency download failed' }
    & $go mod verify
    if ($LASTEXITCODE -ne 0) { throw 'Dependency verification failed' }
    $env:H0_TEST_BINARY = $binaryPath
    & $go test -count=1 -v .
    if ($LASTEXITCODE -ne 0) { throw 'Windows executable protection regressions failed' }
    $executable = Join-Path $work 'trial.exe'
    & $go build -mod=readonly -trimpath -o $executable .
    if ($LASTEXITCODE -ne 0) { throw 'Go build failed' }
    $resultFile = Join-Path $work 'trial-result.json'
    & $executable $binaryPath | Set-Content -LiteralPath $resultFile -Encoding utf8
    if ($LASTEXITCODE -ne 0) { throw 'Native replay failed' }
    $result = Get-Content -LiteralPath $resultFile -Raw | ConvertFrom-Json
    if (-not $result.passed -or @($result.comparisons).Count -ne 24 -or $result.ping_checks -ne 12 -or @($result.sessions).Count -ne 2) { throw 'Replay result counts mismatch' }
    foreach ($session in $result.sessions) {
        if (-not $session.native_exited -or $session.native_exit_code -ne 0) { throw 'Native child exit was not verified' }
    }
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
