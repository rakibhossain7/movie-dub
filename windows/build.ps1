# Makes dist\MovieDub-Windows.zip. Run from anywhere: powershell -File windows\build.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$uvUrl = "https://github.com/astral-sh/uv/releases/download/0.13.13/uv-x86_64-pc-windows-msvc.zip"
$uvSha = "b656d0fee47bfac6d2656743c74131b248aaadcfa7359fa0b0c05b07d8ed576a"
$out = "dist\windows\MovieDub"
Remove-Item dist\windows, dist\MovieDub-Windows.zip -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $out | Out-Null
curl.exe -fsSL -o dist\windows\uv.zip $uvUrl
if ($LASTEXITCODE) { throw "Could not download uv." }
if ((Get-FileHash dist\windows\uv.zip -Algorithm SHA256).Hash -ne $uvSha) { throw "The uv download does not match its expected contents." }
Expand-Archive dist\windows\uv.zip dist\windows\uv
Copy-Item dist\windows\uv\uv.exe, dist\windows\uv\uvw.exe $out
Copy-Item app.py, ui.html, dub.py, keystore.py, whisper_lines.py, gender.py, gender_model.py, LICENSE, THIRD_PARTY.md $out
Copy-Item windows\install.ps1, "windows\Install Movie Dub.cmd", windows\icon.ico $out
Compress-Archive $out dist\MovieDub-Windows.zip
Get-Item dist\MovieDub-Windows.zip
