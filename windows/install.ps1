# Copies Movie Dub into your user folder and adds shortcuts. No administrator rights needed.
$ErrorActionPreference = "Stop"
$to = Join-Path $env:LOCALAPPDATA "Programs\MovieDub"
New-Item -ItemType Directory -Force $to | Out-Null
Copy-Item (Join-Path $PSScriptRoot "*") $to -Recurse -Force
Get-ChildItem $to -Recurse | Unblock-File  # drop the "from the internet" mark left by the zip

Write-Host "Getting Python and the window, one time only..."
& "$to\uv.exe" run --python-preference only-managed --script "$to\app.py" --selftest
if ($LASTEXITCODE) { throw "Setup failed. Check the internet connection and run this again." }

$shell = New-Object -ComObject WScript.Shell
foreach ($folder in [Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop")) {
    $link = $shell.CreateShortcut((Join-Path $folder "Movie Dub.lnk"))
    $link.TargetPath = "$to\uvw.exe"
    $link.Arguments = "run --python-preference only-managed --gui-script `"$to\app.py`""
    $link.WorkingDirectory = $to
    $link.IconLocation = "$to\icon.ico"
    $link.Save()
}
if (-not (Test-Path "$env:SystemRoot\System32\vcruntime140_1.dll")) {
    Write-Warning "Also install the Microsoft Visual C++ Redistributable (x64): https://aka.ms/vs/17/release/vc_redist.x64.exe"
}
Write-Host "Done. Open Movie Dub from the Desktop or the Start menu."
