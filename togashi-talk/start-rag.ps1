param(
    [string]$RagRoot = (Join-Path (Split-Path $PSScriptRoot -Parent) 'Togashi-LLM'),
    [string]$PythonPath,
    [ValidateRange(1, 65535)] [int]$Port = 8767,
    [ValidateRange(1, 20)] [int]$Workers,
    [switch]$SkipBuild,
    [switch]$Lan,
    [string]$LanInterface,
    [string]$VerificationSources = (Join-Path (Split-Path $PSScriptRoot -Parent) 'docs\verification\source-scope.json'),
    [switch]$NoVerification
)

$ErrorActionPreference = 'Stop'
$server = Join-Path $RagRoot 'app_server.py'
if (-not (Test-Path -LiteralPath $server -PathType Leaf)) {
    throw 'Togashi-LLMのapp_server.pyが見つかりません。-RagRootでフォルダーを指定してください。'
}
if (-not $PythonPath) {
    $bundledPython = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
    if (Test-Path -LiteralPath $bundledPython -PathType Leaf) { $PythonPath = $bundledPython }
    else { $PythonPath = (Get-Command python.exe -ErrorAction Stop).Source }
}

if ($Lan) {
    $adapters = [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
        Where-Object { $_.OperationalStatus -eq 'Up' }
    if ($LanInterface) {
        $adapters = $adapters | Where-Object { $_.Name -eq $LanInterface }
    } else {
        $adapters = $adapters | Where-Object {
            $_.NetworkInterfaceType -in 'Wireless80211', 'Ethernet', 'GigabitEthernet', 'FastEthernetT', 'FastEthernetFx' -and
            ($_.GetIPProperties().GatewayAddresses | Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' })
        } | Sort-Object { $_.NetworkInterfaceType -ne 'Wireless80211' }
    }
    $networkAddress = $adapters | ForEach-Object { $_.GetIPProperties().UnicastAddresses } |
        Where-Object {
            $_.Address.AddressFamily -eq 'InterNetwork' -and $_.Address.ToString() -match '^(10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)'
        } | Select-Object -First 1
    if (-not $networkAddress) {
        throw 'LAN用のIPv4アドレスが見つかりません。PCをWi-Fiにつなぐか、-LanInterfaceで接続名を指定してください。'
    }
}

if (-not $SkipBuild) {
    $oldSourceMap = $env:GENERATE_SOURCEMAP
    $env:GENERATE_SOURCEMAP = 'false'
    Push-Location -LiteralPath $PSScriptRoot
    try {
        if (-not (Test-Path -LiteralPath 'node_modules/react-scripts/bin/react-scripts.js')) {
            & npm.cmd ci
            if ($LASTEXITCODE -ne 0) { throw 'npmの依存関係を準備できませんでした。' }
        }
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'フロントのビルドに失敗しました。' }
    } finally {
        Pop-Location
        $env:GENERATE_SOURCEMAP = $oldSourceMap
    }
}

$frontendDir = Join-Path $PSScriptRoot 'build'

$serverArgs = @('--project-root', $RagRoot, '--frontend-dir', $frontendDir, '--port', $Port)
if ($VerificationSources -and -not $NoVerification -and (Test-Path -LiteralPath $VerificationSources -PathType Leaf)) {
    $sourcesPath = (Resolve-Path -LiteralPath $VerificationSources).ProviderPath
    $serverArgs += @('--verification-sources', $sourcesPath)
}
if ($Lan) {
    $interface = "$($networkAddress.Address)/$($networkAddress.PrefixLength)"
    $serverArgs += @('--interface', $interface)
}
if ($Workers) { $serverArgs += @('--workers', $Workers) }
& $PythonPath -B -X utf8 (Join-Path $PSScriptRoot 'server/lan_server.py') @serverArgs
exit $LASTEXITCODE
