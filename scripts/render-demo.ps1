$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path -Parent $PSScriptRoot
$frames = Join-Path $root '.data/demo-frames'
New-Item -ItemType Directory -Path $frames -Force | Out-Null
Get-ChildItem -LiteralPath $frames -Filter '*.png' | Remove-Item
$env:KH_DEMO_DIR = $frames
Push-Location (Join-Path $root 'apps/web')
try {
    npm.cmd exec -- playwright test e2e/demo.spec.ts
} finally { Pop-Location }
$manifest = Join-Path $frames 'frames.txt'
$count = @(Get-ChildItem -LiteralPath $frames -Filter '??.png').Count
if ($count -lt 1) { throw 'The walkthrough produced no frames.' }
$lines = foreach ($index in 1..$count) {
    "file '{0:D2}.png'" -f $index
    'duration 12'
}
$lines += "file '{0:D2}.png'" -f $count
Set-Content -LiteralPath $manifest -Encoding ascii -Value $lines
$target = Join-Path $root 'docs/demo.mp4'
ffmpeg -hide_banner -loglevel error -y -f concat -safe 1 -i $manifest -vf 'fps=24,format=yuv420p' -c:v libx264 -preset fast -crf 26 -movflags +faststart $target
