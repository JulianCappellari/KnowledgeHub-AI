param(
    [ValidateSet('extractive', 'ollama')][string[]]$Provider = @('extractive', 'ollama'),
    [int]$CriticalRuns = 3,
    [int]$Port = 55440
)
# Runs the operational acceptance matrix against a disposable PostgreSQL 17 + pgvector container.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$name = 'knowledgehub-accept-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
$env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
$env:KH_ACCEPT_DATABASE_URL = 'postgresql://knowledgehub:' + $env:POSTGRES_PASSWORD + "@127.0.0.1:${Port}/knowledgehub_test"
$image = 'pgvector/pgvector:0.8.7-pg17@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd'
$python = Join-Path $root '.venv/Scripts/python.exe'
$started = $false
$failed = $false
Push-Location $root
try {
    docker run -d --rm --name $name -p "127.0.0.1:${Port}:5432" -e POSTGRES_PASSWORD `
        -e POSTGRES_USER=knowledgehub -e POSTGRES_DB=knowledgehub_test $image | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not start the disposable database container.' }
    $started = $true
    $ready = $false
    for ($check = 0; $check -lt 30; $check++) {
        docker exec $name pg_isready -h 127.0.0.1 -U knowledgehub -d knowledgehub_test | Out-Null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw 'The disposable database did not start.' }
    foreach ($item in $Provider) {
        $output = ".data/accept-postgres-$item.json"
        & $python -m scripts.evaluate_use_cases --provider $item --critical-runs $CriticalRuns `
            --database-url-env KH_ACCEPT_DATABASE_URL --output $output
        if ($LASTEXITCODE -ne 0) { $failed = $true; Write-Warning "$item matrix reported failures; see $output" }
    }
} finally {
    if ($started) { docker stop $name | Out-Null }
    Remove-Item Env:KH_ACCEPT_DATABASE_URL, Env:POSTGRES_PASSWORD -ErrorAction SilentlyContinue
    Pop-Location
}
if ($failed) { exit 1 }
