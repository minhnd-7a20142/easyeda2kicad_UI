#Requires -Version 5.1
[CmdletBinding()]
param(
    [string]$ReleaseDirectory = 'E:\Downloads\Programs\EasyEDALoader',
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Windows.Forms

$PluginHrid = 'EasyEDA-Loader'
$PluginGuid = '8035C261-E5FE-403B-A9B5-9ABFFB6E0EF5'
$PluginVersionGuid = '7042BC82-F870-462D-86AF-B158AC75C490'
$LegacyConfig = Join-Path (Join-Path $env:LOCALAPPDATA 'EasyEDALoader') 'library-paths.json'
$DefaultLibraryDir = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'AltiumEE'

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Restart-Elevated {
    $arguments = @(
        '-NoProfile',
        '-ExecutionPolicy', 'Bypass',
        '-File', ('"' + $PSCommandPath + '"'),
        '-ReleaseDirectory', ('"' + $ReleaseDirectory + '"')
    )
    if ($DryRun) { $arguments += '-DryRun' }
    $process = Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList $arguments -Wait -PassThru
    exit $process.ExitCode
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

function Restore-LegacyLibraryLink {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return }
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.LinkType -ne 'SymbolicLink') { return }

    Remove-Item -LiteralPath $Path -Force
    $fileName = [IO.Path]::GetFileName($Path)
    $backup = Get-ChildItem -LiteralPath $DefaultLibraryDir -Filter "$fileName.before-link.*.bak" -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    if ($backup) { Move-Item -LiteralPath $backup.FullName -Destination $Path }
}

function Write-OriginalRegistryEntry {
    param(
        [Parameter(Mandatory)][string]$RegistryPath,
        [Parameter(Mandatory)][string]$DeployPath
    )

    [xml]$xml = Get-Content -LiteralPath $RegistryPath -Encoding UTF8
    foreach ($entry in @($xml.Extensions.Item | Where-Object { $_.HRID -eq $PluginHrid })) {
        [void]$xml.Extensions.RemoveChild($entry)
    }

    $item = $xml.CreateElement('Item')
    $item.SetAttribute('HRID', $PluginHrid)
    $item.SetAttribute('Guid', $PluginGuid)
    $oleDate = ([datetime]::Today - [datetime]'1899-12-30').TotalDays.ToString('F7')
    $fields = [ordered]@{
        Path = $DeployPath
        Status = '0'
        VaultGuid = ''
        CreatedBy = 'Altium, Inc.'
        CategoryGuid = '793A1F67-0B22-4E01-A5DE-3176A1E8C60D'
        CategoryName = ''
        ReadMe = ''
        Help = ''
        Requirements = ''
        Title = $PluginHrid
        ShortDescription = 'EasyEDA-Loader'
        LongDescription = 'Loads EasyEDA components into Altium Designer'
        SmallImage = ''
        LargeImage = ''
        Version = '1.0.0.0'
        VersionGuid = $PluginVersionGuid
        ReleasedDate = $oleDate
        ReleaseNotes = ''
        DateInstalled = $oleDate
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

    $settings = New-Object System.Xml.XmlWriterSettings
    $settings.Indent = $true
    $settings.Encoding = New-Object System.Text.UTF8Encoding($false)
    $writer = [System.Xml.XmlWriter]::Create($RegistryPath, $settings)
    try { $xml.Save($writer) } finally { $writer.Dispose() }
}

function Install-OriginalEasyEdaLoader {
    $distPath = Join-Path $ReleaseDirectory 'dist'
    $requiredFiles = @(
        'EasyEDA-Loader.dll',
        'EasyEDA-Loader.dll.config',
        'EasyEDA-Loader.Ins',
        'EasyEDA-Loader.rcs',
        'Newtonsoft.Json.dll',
        'Microsoft.Bcl.AsyncInterfaces.dll'
    )
    foreach ($name in $requiredFiles) {
        if (-not (Test-Path -LiteralPath (Join-Path $distPath $name))) {
            throw "Không tìm thấy file bản gốc: $distPath\$name"
        }
    }

    $extensionRoot = Find-AltiumExtensionsRoot
    if (-not $extensionRoot) { throw 'Không tìm thấy thư mục Extensions của Altium Designer.' }
    $registryPath = Join-Path $extensionRoot 'ExtensionsRegistry.xml'
    if (-not (Test-Path -LiteralPath $registryPath)) { throw "Không tìm thấy $registryPath" }

    if ($DryRun) {
        return [pscustomobject]@{
            Source = $distPath
            ExtensionRoot = $extensionRoot
            OriginalDllHash = (Get-FileHash -LiteralPath (Join-Path $distPath 'EasyEDA-Loader.dll') -Algorithm SHA256).Hash
        }
    }

    if (Get-Process -Name 'X2' -ErrorAction SilentlyContinue) {
        throw 'Altium Designer đang chạy. Hãy lưu công việc, đóng Altium rồi chạy lại tool.'
    }

    New-Item -ItemType Directory -Path $DefaultLibraryDir -Force | Out-Null
    Restore-LegacyLibraryLink -Path (Join-Path $DefaultLibraryDir 'EasyEDA.schlib')
    Restore-LegacyLibraryLink -Path (Join-Path $DefaultLibraryDir 'EasyEDA.pcblib')

    if (Test-Path -LiteralPath $LegacyConfig) {
        Remove-Item -LiteralPath $LegacyConfig -Force
        $configDir = Split-Path $LegacyConfig -Parent
        if (-not (Get-ChildItem -LiteralPath $configDir -Force -ErrorAction SilentlyContinue)) {
            Remove-Item -LiteralPath $configDir -Force
        }
    }

    $deployPath = Join-Path $extensionRoot $PluginHrid
    $resolvedRoot = [IO.Path]::GetFullPath($extensionRoot).TrimEnd('\')
    $resolvedDeploy = [IO.Path]::GetFullPath($deployPath)
    if (-not $resolvedDeploy.StartsWith($resolvedRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Đường dẫn cài plugin không hợp lệ; đã hủy thao tác.'
    }

    $registryBackup = "$registryPath.before-original-EasyEDALoader.$(Get-Date -Format 'yyyyMMdd_HHmmss').bak"
    Copy-Item -LiteralPath $registryPath -Destination $registryBackup

    if (Test-Path -LiteralPath $deployPath) {
        Remove-Item -LiteralPath $deployPath -Recurse -Force
    }
    New-Item -ItemType Directory -Path $deployPath -Force | Out-Null
    Copy-Item -Path (Join-Path $distPath '*') -Destination $deployPath -Force
    Write-OriginalRegistryEntry -RegistryPath $registryPath -DeployPath $deployPath

    $sourceHash = (Get-FileHash -LiteralPath (Join-Path $distPath 'EasyEDA-Loader.dll') -Algorithm SHA256).Hash
    $installedHash = (Get-FileHash -LiteralPath (Join-Path $deployPath 'EasyEDA-Loader.dll') -Algorithm SHA256).Hash
    if ($sourceHash -ne $installedHash) { throw 'DLL sau khi cài không khớp với DLL bản gốc.' }

    return [pscustomobject]@{
        Source = $distPath
        InstalledTo = $deployPath
        DllHash = $installedHash
        RegistryBackup = $registryBackup
    }
}

try {
    if (-not $DryRun -and -not (Test-IsAdministrator)) {
        Restart-Elevated
    }

    $result = Install-OriginalEasyEdaLoader
    if ($DryRun) {
        $result | Format-List
    } else {
        $message = "Đã cài EasyEDALoader bản nguyên gốc thành công.`r`n`r`nNguồn: $($result.Source)`r`nĐích: $($result.InstalledTo)`r`n`r`nHãy mở lại Altium Designer."
        [Windows.Forms.MessageBox]::Show($message, 'Cài đặt hoàn tất', 'OK', 'Information') | Out-Null
    }
} catch {
    if ($DryRun) { throw }
    [Windows.Forms.MessageBox]::Show($_.Exception.Message, 'Không thể cài EasyEDALoader', 'OK', 'Error') | Out-Null
    exit 1
}
