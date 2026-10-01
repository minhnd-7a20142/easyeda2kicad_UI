param(
    [ValidatePattern('^\d+\.\d+\.\d+$')]
    [string]$Version = '1.0.0'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$venvRoot = Join-Path $projectRoot '.build-venv'
$venvPython = Join-Path $venvRoot 'Scripts\python.exe'
$distRoot = Join-Path $projectRoot 'dist'
$releaseRoot = Join-Path $projectRoot 'release'

if (-not (Get-Command python.exe -ErrorAction SilentlyContinue)) {
    throw 'Không tìm thấy Python. Hãy cài Python 3.10 trở lên và chạy lại.'
}

if (-not (Test-Path -LiteralPath $venvPython)) {
    & python.exe -m venv $venvRoot
    if ($LASTEXITCODE -ne 0) { throw 'Không thể tạo môi trường build riêng.' }
}

& $venvPython -m pip install --disable-pip-version-check --requirement (Join-Path $projectRoot 'requirements-build.txt')
if ($LASTEXITCODE -ne 0) { throw 'Không thể cài dependency build.' }

Push-Location $projectRoot
try {
    & $venvPython -m PyInstaller --noconfirm --clean --onefile --windowed --name HardwareGitManager launcher.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build thất bại.' }

    Copy-Item -LiteralPath (Join-Path $projectRoot 'Switch-GitHub-Account.cmd') -Destination $distRoot -Force
    Copy-Item -LiteralPath (Join-Path $projectRoot 'Sign-Out-GitHub.cmd') -Destination $distRoot -Force
}
finally {
    Pop-Location
}

$isccCandidates = @(@(
    (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
) | Where-Object { $_ -and (Test-Path -LiteralPath $_) })

if (-not $isccCandidates) {
    throw 'Không tìm thấy Inno Setup 6. Cài Inno Setup 6 rồi chạy lại Build-Release.cmd.'
}

New-Item -ItemType Directory -Path $releaseRoot -Force | Out-Null
$env:HGM_VERSION = $Version
$iscc = $isccCandidates | Select-Object -First 1
& $iscc /Qp (Join-Path $projectRoot 'installer\HardwareGitManager.iss')
if ($LASTEXITCODE -ne 0) { throw 'Tạo bộ cài thất bại.' }

$installer = Join-Path $releaseRoot "Hardware-Git-Manager-Setup-$Version.exe"
if (-not (Test-Path -LiteralPath $installer)) {
    throw "Không tìm thấy bộ cài sau khi build: $installer"
}

$hash = Get-FileHash -Algorithm SHA256 -LiteralPath $installer
$hashLine = "$($hash.Hash.ToLowerInvariant())  $([IO.Path]::GetFileName($installer))"
Set-Content -LiteralPath ($installer + '.sha256') -Value $hashLine -Encoding ascii

Write-Host ''
Write-Host 'Build hoàn tất:'
Write-Host "  $installer"
Write-Host "  $installer.sha256"
