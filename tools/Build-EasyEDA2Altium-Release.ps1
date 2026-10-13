#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidatePattern('^\d+\.\d+\.\d+$')]
    [string]$Version = '1.0.1'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path $PSScriptRoot -Parent
$venvRoot = Join-Path $repoRoot '.build-venv'
$venvPython = Join-Path $venvRoot 'Scripts\python.exe'
$distRoot = Join-Path $repoRoot 'dist'
$releaseRoot = Join-Path $repoRoot 'release'

if (-not (Get-Command python.exe -ErrorAction SilentlyContinue)) {
    throw 'Không tìm thấy Python. Hãy cài Python 3.10 trở lên và chạy lại.'
}

if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
    & python.exe -m venv $venvRoot
    if ($LASTEXITCODE -ne 0) { throw 'Không thể tạo môi trường build riêng.' }
}

& $venvPython -m pip install --disable-pip-version-check `
    --requirement (Join-Path $repoRoot 'requirements.txt') `
    --requirement (Join-Path $repoRoot 'requirements-build.txt')
if ($LASTEXITCODE -ne 0) { throw 'Không thể cài dependency build.' }

Push-Location $repoRoot
try {
    & $venvPython -m PyInstaller `
        --noconfirm `
        --clean `
        --onefile `
        --windowed `
        --name EasyEDA2Altium `
        --paths (Join-Path $repoRoot 'src') `
        --collect-all altium_monkey `
        (Join-Path $repoRoot 'app.py')
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build thất bại.' }
}
finally {
    Pop-Location
}

$isccCandidates = @(@(
    (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
) | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) })

if (-not $isccCandidates.Count) {
    throw 'Không tìm thấy Inno Setup 6. Hãy cài Inno Setup 6 rồi chạy lại.'
}

New-Item -ItemType Directory -Path $releaseRoot -Force | Out-Null
$env:EASYEDA2ALTIUM_VERSION = $Version
$iscc = $isccCandidates | Select-Object -First 1
& $iscc /Qp (Join-Path $repoRoot 'installer\EasyEDA2Altium.iss')
if ($LASTEXITCODE -ne 0) { throw 'Tạo bộ cài EasyEDA2Altium thất bại.' }

$installer = Join-Path $releaseRoot "EasyEDA2Altium-Setup-$Version.exe"
if (-not (Test-Path -LiteralPath $installer -PathType Leaf)) {
    throw "Không tìm thấy bộ cài sau khi build: $installer"
}

$hash = Get-FileHash -Algorithm SHA256 -LiteralPath $installer
$hashLine = "$($hash.Hash.ToLowerInvariant())  $([IO.Path]::GetFileName($installer))"
Set-Content -LiteralPath ($installer + '.sha256') -Value $hashLine -Encoding ascii

Write-Host ''
Write-Host 'Build hoàn tất:' -ForegroundColor Green
Write-Host "  $installer"
Write-Host "  $installer.sha256"
