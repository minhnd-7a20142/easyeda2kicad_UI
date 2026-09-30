#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$SkipLibrarySelection,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$PluginHrid = 'EasyEDA-Loader'
$PluginGuid = '8035C261-E5FE-403B-A9B5-9ABFFB6E0EF5'
$PluginVersionGuid = '7042BC82-F870-462D-86AF-B158AC75C490'
$RepoRoot = Split-Path $PSScriptRoot -Parent
$DistPath = Join-Path $RepoRoot 'plugin-dist'

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Restart-Elevated {
    $arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($SkipLibrarySelection) { $arguments += ' -SkipLibrarySelection' }
    Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList $arguments | Out-Null
}

function Find-AltiumExtensionsRoot {
    $base = 'C:\ProgramData\Altium'
    if (-not (Test-Path -LiteralPath $base)) { return $null }
    $candidate = Get-ChildItem -LiteralPath $base -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '^Altium Designer \{[0-9A-Fa-f-]+\}$' } |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'Extensions') } |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    if ($candidate) { return Join-Path $candidate.FullName 'Extensions' }
    return $null
}

function Update-ExtensionsRegistry {
    param([string]$RegistryPath, [string]$DeployPath)
    [xml]$xml = Get-Content -LiteralPath $RegistryPath -Encoding UTF8
    $existing = @($xml.Extensions.Item | Where-Object { $_.HRID -eq $PluginHrid })
    if ($existing.Count) {
        $existing[0].Path = $DeployPath
    } else {
        $item = $xml.CreateElement('Item')
        $item.SetAttribute('HRID', $PluginHrid)
        $item.SetAttribute('Guid', $PluginGuid)
        $oleDate = ([datetime]::Today - [datetime]'1899-12-30').TotalDays.ToString('F7')
        $fields = [ordered]@{
            Path = $DeployPath; Status = '0'; VaultGuid = ''; CreatedBy = 'Altium, Inc.'
            CategoryGuid = '793A1F67-0B22-4E01-A5DE-3176A1E8C60D'; CategoryName = ''
            ReadMe = ''; Help = ''; Requirements = ''; Title = $PluginHrid
            ShortDescription = 'EasyEDA-Loader'; LongDescription = 'Loads EasyEDA components into Altium Designer'
            SmallImage = ''; LargeImage = ''; Version = '1.0.1.0'; VersionGuid = $PluginVersionGuid
            ReleasedDate = $oleDate; ReleaseNotes = ''; DateInstalled = $oleDate
        }
        foreach ($key in $fields.Keys) {
            $element = $xml.CreateElement($key)
            $element.InnerText = [string]$fields[$key]
            [void]$item.AppendChild($element)
        }
        $platformVersions = $xml.CreateElement('PlatformVersions')
        foreach ($name in @('DXP', 'EDP', 'MaxDXP', 'MaxEDP')) {
            $element = $xml.CreateElement($name)
            $build = if ($name -like 'Max*') { '0.0.0.0' } else { '1.0.16.41' }
            $element.SetAttribute('BuildNumber', $build)
            [void]$platformVersions.AppendChild($element)
        }
        [void]$item.AppendChild($platformVersions)
        [void]$xml.Extensions.AppendChild($item)
    }
    $settings = New-Object System.Xml.XmlWriterSettings
    $settings.Indent = $true
    $settings.Encoding = New-Object System.Text.UTF8Encoding($false)
    $writer = [System.Xml.XmlWriter]::Create($RegistryPath, $settings)
    try { $xml.Save($writer) } finally { $writer.Dispose() }
}

if (-not $DryRun -and -not (Test-IsAdministrator)) {
    Restart-Elevated
    exit 0
}

$extensionRoot = Find-AltiumExtensionsRoot
if (-not $extensionRoot) {
    throw 'Không tìm thấy thư mục Extensions. Hãy cài Altium Designer trước rồi chạy lại.'
}

$requiredFiles = @(
    'EasyEDA-Loader.dll', 'EasyEDA-Loader.dll.config', 'EasyEDA-Loader.Ins',
    'EasyEDA-Loader.rcs', 'Newtonsoft.Json.dll', 'Microsoft.Bcl.AsyncInterfaces.dll'
)
foreach ($name in $requiredFiles) {
    if (-not (Test-Path -LiteralPath (Join-Path $DistPath $name))) {
        throw "Bộ cài trong repo thiếu file: plugin-dist\$name"
    }
}
if ($DryRun) {
    Write-Host 'Dry-run thành công: bộ plugin tùy chỉnh trong repo có đủ file.' -ForegroundColor Green
    return
}
if (Get-Process -Name 'X2' -ErrorAction SilentlyContinue) {
    throw 'Altium Designer đang chạy. Hãy lưu công việc, đóng Altium rồi chạy lại bộ cài.'
}

$deployDir = Join-Path $extensionRoot $PluginHrid
New-Item -ItemType Directory -Path $deployDir -Force | Out-Null
Copy-Item -Path (Join-Path $DistPath '*') -Destination $deployDir -Force

$registryPath = Join-Path $extensionRoot 'ExtensionsRegistry.xml'
if (-not (Test-Path -LiteralPath $registryPath)) { throw "Không tìm thấy $registryPath" }
$backupPath = "$registryPath.before-EasyEDALoader.$(Get-Date -Format 'yyyyMMdd_HHmmss').bak"
Copy-Item -LiteralPath $registryPath -Destination $backupPath
Update-ExtensionsRegistry -RegistryPath $registryPath -DeployPath $deployDir

[xml]$verify = Get-Content -LiteralPath $registryPath -Encoding UTF8
$entry = @($verify.Extensions.Item | Where-Object { $_.HRID -eq $PluginHrid })
if (-not $entry.Count -or -not (Test-Path -LiteralPath (Join-Path $deployDir 'EasyEDA-Loader.dll'))) {
    throw 'Cài đặt không vượt qua bước kiểm tra cuối.'
}

Write-Host ''
Write-Host 'Đã cài EasyEDALoader tùy chỉnh thành công.' -ForegroundColor Green
Write-Host "Plugin: $deployDir"
Write-Host "Registry backup: $backupPath"

if (-not $SkipLibrarySelection) {
    & (Join-Path $PSScriptRoot 'Library-Link-Manager.ps1')
}

