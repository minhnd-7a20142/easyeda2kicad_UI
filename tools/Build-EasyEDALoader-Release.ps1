#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+(?:-custom\.[0-9]+)?$')]
    [string]$Version = '1.0.1-custom.1',

    [ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$')]
    [string]$NumericVersion = '1.0.1.1'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path $PSScriptRoot -Parent
$distRoot = Join-Path $repoRoot 'plugin-dist'
$releaseRoot = Join-Path $repoRoot 'release'
$requiredFiles = @(
    'EasyEDA-Loader.dll',
    'EasyEDA-Loader.dll.config',
    'EasyEDA-Loader.Ins',
    'EasyEDA-Loader.rcs',
    'Newtonsoft.Json.dll',
    'Microsoft.Bcl.AsyncInterfaces.dll'
)

foreach ($name in $requiredFiles) {
    $path = Join-Path $distRoot $name
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Thiếu file plugin bắt buộc: $path"
    }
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
$env:EASYEDA_LOADER_VERSION = $Version
$env:EASYEDA_LOADER_NUMERIC_VERSION = $NumericVersion
$iscc = $isccCandidates | Select-Object -First 1
& $iscc /Qp (Join-Path $repoRoot 'installer\EasyEDALoader.iss')
if ($LASTEXITCODE -ne 0) { throw 'Tạo bộ cài EasyEDALoader thất bại.' }

$installer = Join-Path $releaseRoot "EasyEDALoader-Setup-$Version.exe"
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
