param(
    [int]$Port = 8000,
    [switch]$Ollama,
    [switch]$Demo,
    [switch]$Rebuild
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    $python = Join-Path $root '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $python)) { python -m venv .venv }
    $lockHash = (Get-FileHash -LiteralPath 'requirements.txt').Hash
    $stamp = '.venv/knowledgehub-lock.txt'
    if ($Rebuild -or -not (Test-Path -LiteralPath $stamp) -or (Get-Content -LiteralPath $stamp) -ne $lockHash) {
        & $python -m pip install --disable-pip-version-check -r requirements.txt
        Set-Content -LiteralPath $stamp -Value $lockHash
    }
    if ($Rebuild -or -not (Test-Path -LiteralPath 'apps/web/out/index.html')) {
        Push-Location 'apps/web'
        try {
            $env:NEXT_TELEMETRY_DISABLED = '1'
            npm.cmd ci --ignore-scripts --no-fund
            npm.cmd run build
        } finally { Pop-Location }
    }
    if ($Ollama) { $env:KH_PROVIDER = 'ollama' }
    $env:APP_ORIGIN = "http://127.0.0.1:$Port"
    $initArguments = @('-m', 'apps.api.app.cli', 'init', '--if-missing')
    if ($Demo) { $initArguments += '--demo' }
    & $python @initArguments
    Write-Host "KnowledgeHub AI: $env:APP_ORIGIN"
    & $python -m apps.api.app.cli serve --port $Port
} finally { Pop-Location }
