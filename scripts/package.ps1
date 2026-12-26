param(
    [string]$Version = "2.3.0"
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

Write-Host "[1/4] Building executable with PyInstaller..."
$venvActivate = Join-Path $repo ".venv\Scripts\Activate.ps1"
if (-not (Test-Path $venvActivate)) {
    throw "Virtual environment activation script not found at $venvActivate"
}

& $venvActivate
pyinstaller --noconfirm --clean --onefile --windowed --name Editorial --icon assets\editorial.ico --add-data "assets\editorial.ico;assets" --add-data "assets\editorial_icon.png;assets" --add-data "assets\editorial_wordmark_dark.png;assets" --add-data "assets\editorial_wordmark_light.png;assets" --add-data "LICENSE;." --add-data "THIRD_PARTY_LICENSES.txt;." --collect-all en_core_web_sm --collect-all pyspellchecker --collect-all docx --hidden-import regex._regex editorial.py
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE (close any running Editorial.exe first)."
}

Write-Host "[2/4] Creating portable ZIP package and extracting dictionary..."
$distExe = Join-Path $repo "dist\Editorial.exe"
if (-not (Test-Path $distExe)) {
    throw "Expected executable not found at $distExe"
}

# Extract and decompress the spellchecker dictionary
$distDict = Join-Path $repo "dist\dictionary.json"
python -c "import gzip, json, pkgutil, os; data = pkgutil.get_data('spellchecker', 'resources/en.json.gz'); open(r'$distDict', 'w', encoding='utf-8').write(json.dumps(json.loads(gzip.decompress(data).decode('utf-8')), indent=2))"
if (-not (Test-Path $distDict)) {
    Write-Warning "Could not extract dictionary.json from spellchecker"
}

# Copy cliches.txt, redundancies.txt, word_confusions.json, license files, and help/ directory to dist/
Copy-Item -Path (Join-Path $repo "cliches.txt") -Destination (Join-Path $repo "dist\cliches.txt") -Force
Copy-Item -Path (Join-Path $repo "redundancies.txt") -Destination (Join-Path $repo "dist\redundancies.txt") -Force
Copy-Item -Path (Join-Path $repo "word_confusions.json") -Destination (Join-Path $repo "dist\word_confusions.json") -Force
Copy-Item -Path (Join-Path $repo "LICENSE") -Destination (Join-Path $repo "dist\LICENSE") -Force
Copy-Item -Path (Join-Path $repo "THIRD_PARTY_LICENSES.txt") -Destination (Join-Path $repo "dist\THIRD_PARTY_LICENSES.txt") -Force
if (Test-Path (Join-Path $repo "dist\help")) {
    Remove-Item -Path (Join-Path $repo "dist\help") -Recurse -Force
}
Copy-Item -Path (Join-Path $repo "help") -Destination (Join-Path $repo "dist\help") -Recurse -Force

$releaseDir = Join-Path $repo "release"
New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null

$portableZip = Join-Path $releaseDir ("Editorial-{0}-portable.zip" -f $Version)
if (Test-Path $portableZip) {
    Remove-Item -Path $portableZip -Force
}

$portableStage = Join-Path $releaseDir ("portable-{0}" -f $Version)
if (Test-Path $portableStage) {
    Remove-Item -Path $portableStage -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $portableStage | Out-Null
Copy-Item -Path $distExe -Destination (Join-Path $portableStage "Editorial.exe") -Force
if (Test-Path $distDict) {
    Copy-Item -Path $distDict -Destination (Join-Path $portableStage "dictionary.json") -Force
}
$distCliches = Join-Path $repo "dist\cliches.txt"
if (Test-Path $distCliches) {
    Copy-Item -Path $distCliches -Destination (Join-Path $portableStage "cliches.txt") -Force
}
$distRedundancies = Join-Path $repo "dist\redundancies.txt"
if (Test-Path $distRedundancies) {
    Copy-Item -Path $distRedundancies -Destination (Join-Path $portableStage "redundancies.txt") -Force
}
$distConfusions = Join-Path $repo "dist\word_confusions.json"
if (Test-Path $distConfusions) {
    Copy-Item -Path $distConfusions -Destination (Join-Path $portableStage "word_confusions.json") -Force
}
foreach ($licFile in @("LICENSE", "THIRD_PARTY_LICENSES.txt")) {
    $srcLic = Join-Path $repo $licFile
    if (Test-Path $srcLic) {
        Copy-Item -Path $srcLic -Destination (Join-Path $portableStage $licFile) -Force
    }
}
if (Test-Path (Join-Path $portableStage "help")) {
    Remove-Item -Path (Join-Path $portableStage "help") -Recurse -Force
}
Copy-Item -Path (Join-Path $repo "help") -Destination (Join-Path $portableStage "help") -Recurse -Force
Compress-Archive -Path (Join-Path $portableStage "*") -DestinationPath $portableZip -CompressionLevel Optimal
Remove-Item -Path $portableStage -Recurse -Force

Write-Host "[3/4] Updating installer version to $Version..."
$issPath = Join-Path $repo "installer\Editorial.iss"
$iss = Get-Content $issPath -Raw
$newVersionLine = "#define MyAppVersion `"$Version`""
$pattern = '(?m)^\s*#define\s+MyAppVersion\s+"[^"]*"\s*$'
$match = [Regex]::Match($iss, $pattern)
if (-not $match.Success) {
    throw "Could not find MyAppVersion define in $issPath"
}

$currentLine = $match.Value.Trim()
if ($currentLine -eq $newVersionLine) {
    throw "Version must be incremented before build. MyAppVersion is already $Version"
}

$updated = [Regex]::Replace($iss, $pattern, $newVersionLine, 1)
if ($updated -eq $iss) {
    throw "Could not update MyAppVersion in $issPath"
}
Set-Content -Path $issPath -Value $updated -Encoding UTF8

Write-Host "[4/4] Building installer (if Inno Setup is installed)..."
$isccCandidates = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
)
$iscc = $isccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $iscc) {
    Write-Warning "Inno Setup (ISCC.exe) not found. EXE and portable ZIP were built, but installer was skipped."
    Write-Host "Install Inno Setup 6 from https://jrsoftware.org/isinfo.php and rerun this script."
    exit 0
}

& $iscc $issPath
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup (ISCC.exe) failed with exit code $LASTEXITCODE."
}

# Generate SHA256SUMS.txt for all release artifacts (#25)
$checksumPath = Join-Path $releaseDir "SHA256SUMS.txt"
$artifactPaths = @(
    (Join-Path $releaseDir ("Editorial-Setup-{0}.exe" -f $Version)),
    $portableZip
) | Where-Object { Test-Path $_ }
$hashLines = foreach ($art in $artifactPaths) {
    $h = (Get-FileHash -Path $art -Algorithm SHA256).Hash.ToLowerInvariant()
    "{0}  {1}" -f $h, (Split-Path -Leaf $art)
}
Set-Content -Path $checksumPath -Value $hashLines -Encoding ASCII
Write-Host "Wrote SHA-256 checksums to $checksumPath"
Write-Host "Packaging complete. Installer output is in .\\release"
