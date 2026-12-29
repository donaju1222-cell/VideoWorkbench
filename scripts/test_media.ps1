$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
Set-Location $projectRoot
New-Item -ItemType Directory -Force test-output/media | Out-Null
ffmpeg -v error -nostdin -y -f lavfi -i 'testsrc2=size=320x180:rate=24' -t 2 -c:v libx264 test-output/media/h264.mp4
if ($LASTEXITCODE -ne 0) { throw 'H264 fixture failed' }
ffmpeg -v error -nostdin -y -f lavfi -i 'testsrc2=size=320x180:rate=24' -t 2 -c:v libx265 -x265-params log-level=error test-output/media/hevc.mp4
if ($LASTEXITCODE -ne 0) { throw 'HEVC fixture failed' }
ffmpeg -v error -nostdin -y -f lavfi -i 'testsrc2=size=320x180:rate=24' -t 2 -c:v libaom-av1 -cpu-used 8 test-output/media/av1.mkv
if ($LASTEXITCODE -ne 0) { throw 'AV1 fixture failed' }
$env:PYTHONPATH="$projectRoot\src"
python scripts/verify_media.py
exit $LASTEXITCODE
