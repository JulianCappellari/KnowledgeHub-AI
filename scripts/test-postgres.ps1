param([int]$Port = 55439)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path -Parent $PSScriptRoot
$name = 'knowledgehub-qa-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
$env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
$env:KH_TEST_DATABASE_URL = 'postgresql://knowledgehub:' + $env:POSTGRES_PASSWORD + "@127.0.0.1:${Port}/knowledgehub_test"
$image = 'pgvector/pgvector:0.8.7-pg17@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd'
$started = $false
Push-Location $root
try {
    $dockerArgs = @('run','-d','--rm','--name',$name,'-p',"127.0.0.1:${Port}:5432",
        '-e','POSTGRES_PASSWORD','-e','POSTGRES_USER=knowledgehub','-e','POSTGRES_DB=knowledgehub_test',$image)
    docker @dockerArgs | Out-Null
    $started = $true
    $ready = $false
    for ($check = 0; $check -lt 25; $check++) {
        $PSNativeCommandUseErrorActionPreference = $false
        docker exec $name pg_isready -h 127.0.0.1 -U knowledgehub -d knowledgehub_test | Out-Null
        $ready = $LASTEXITCODE -eq 0
        $PSNativeCommandUseErrorActionPreference = $true
        if ($ready) { break }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw 'The disposable test database did not start.' }
    & (Join-Path $root '.venv/Scripts/python.exe') -m pytest -q --basetemp ".data/$name"
} finally {
    if ($started) { docker stop $name | Out-Null }
    Remove-Item Env:KH_TEST_DATABASE_URL,Env:POSTGRES_PASSWORD -ErrorAction SilentlyContinue
    Pop-Location
}
