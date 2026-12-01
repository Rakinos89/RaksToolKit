
# Build RaksToolKit for Windows and prepare a portable ZIP release.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$versionLine = Get-Content (Join-Path $PSScriptRoot 'main.py') |
    Where-Object { $_ -match "^VERSION\s*=\s*'([^']+)'\s*$" } |
    Select-Object -First 1

if (-not $versionLine -or $versionLine -notmatch "^VERSION\s*=\s*'([0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?)'\s*$") {
    throw 'Cannot determine version from main.py.'
}

$version = $Matches[1]
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$icon = Join-Path $PSScriptRoot 'assets\icons\rakstoolkit.ico'

if (-not (Test-Path $python)) {
    throw 'Missing virtual environment.'
}

if (-not (Test-Path $icon)) {
    throw 'Missing application icon.'
}

& $python -m PyInstaller --version

if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller is not installed in .venv.'
}

# Build the main application.
Write-Host 'Building RaksToolKit...'

& $python -m PyInstaller --noconfirm --clean RaksToolKit.spec

if ($LASTEXITCODE -ne 0) {
    throw 'Application build failed.'
}

$buildFolder = Join-Path $PSScriptRoot 'dist\RaksToolKit'
$exe = Join-Path $buildFolder 'RaksToolKit.exe'
$internal = Join-Path $buildFolder '_internal'

if (-not (Test-Path $exe -PathType Leaf)) {
    throw 'Expected application executable not found.'
}

if (-not (Test-Path $internal -PathType Container)) {
    throw 'Expected runtime directory not found.'
}

# Build the standalone updater.
Write-Host 'Building RaksToolKitUpdater...'

& $python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --console `
    --name RaksToolKitUpdater `
    --icon $icon `
    updater_entry.py

if ($LASTEXITCODE -ne 0) {
    throw 'Updater build failed.'
}

$updater = Join-Path $PSScriptRoot 'dist\RaksToolKitUpdater.exe'
$bundledUpdater = Join-Path $internal 'RaksToolKitUpdater.exe'

if (-not (Test-Path $updater -PathType Leaf)) {
    throw 'Expected updater executable not found.'
}

Copy-Item $updater $bundledUpdater -Force

if (-not (Test-Path $bundledUpdater -PathType Leaf)) {
    throw 'Updater bundling failed.'
}

# Create portable release archive.
$zip = Join-Path $PSScriptRoot "dist\RaksToolKit-v$version-Windows-x64.zip"
$checksum = "$zip.sha256.txt"

if (Test-Path $zip) {
    Remove-Item $zip -Force
}

Compress-Archive `
    -Path $buildFolder `
    -DestinationPath $zip `
    -CompressionLevel Optimal

$hash = (Get-FileHash -Path $zip -Algorithm SHA256).Hash.ToLowerInvariant()

"$hash  $(Split-Path $zip -Leaf)" |
    Set-Content -Path $checksum -Encoding ascii

Write-Host ''
Write-Host "Built: $exe"
Write-Host "Bundled updater: $bundledUpdater"
Write-Host "Release ZIP: $zip"
Write-Host "SHA-256: $hash"
Write-Host 'Test the extracted ZIP on Windows before publishing.'
