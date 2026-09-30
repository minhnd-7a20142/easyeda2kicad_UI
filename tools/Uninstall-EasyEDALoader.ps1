#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$RemoveLinks,
    [switch]$RemoveLocalConfig,
    [switch]$Yes,
    [switch]$NoGui
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$PluginHrid = 'EasyEDA-Loader'
$LocalConfig = Join-Path (Join-Path $env:LOCALAPPDATA 'EasyEDALoader') 'library-paths.json'
$PluginLibraryDir = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'AltiumEE'
$PluginSchLib = Join-Path $PluginLibraryDir 'EasyEDA.schlib'
$PluginPcbLib = Join-Path $PluginLibraryDir 'EasyEDA.pcblib'

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Restart-Elevated {
    param([string[]]$ForwardArguments)
    $arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($ForwardArguments.Count) { $arguments += ' ' + ($ForwardArguments -join ' ') }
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

function Remove-PluginRegistryEntry {
    param([Parameter(Mandatory)][string]$RegistryPath)
    if (-not (Test-Path -LiteralPath $RegistryPath)) { return $null }
    [xml]$xml = Get-Content -LiteralPath $RegistryPath -Encoding UTF8
    $entries = @($xml.Extensions.Item | Where-Object { $_.HRID -eq $PluginHrid })
    if (-not $entries.Count) { return $null }
    $backup = "$RegistryPath.before-uninstall.$(Get-Date -Format 'yyyyMMdd_HHmmss').bak"
    Copy-Item -LiteralPath $RegistryPath -Destination $backup
    foreach ($entry in $entries) { [void]$xml.Extensions.RemoveChild($entry) }
    $settings = New-Object System.Xml.XmlWriterSettings
    $settings.Indent = $true
    $settings.Encoding = New-Object System.Text.UTF8Encoding($false)
    $writer = [System.Xml.XmlWriter]::Create($RegistryPath, $settings)
    try { $xml.Save($writer) } finally { $writer.Dispose() }
    return $backup
}

function Remove-OnlySymbolicLink {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.LinkType -ne 'SymbolicLink') { return $false }
    Remove-Item -LiteralPath $Path -Force
    return $true
}

function Uninstall-EasyEDALoader {
    param([bool]$RemoveLinkFiles, [bool]$RemoveConfig)
    if (-not (Test-IsAdministrator)) { throw 'Cần quyền Administrator để gỡ plugin.' }
    if (Get-Process -Name 'X2' -ErrorAction SilentlyContinue) {
        throw 'Altium Designer đang chạy. Hãy đóng Altium trước khi gỡ plugin.'
    }

    $extensionRoot = Find-AltiumExtensionsRoot
    $removedPlugin = $false
    $registryBackup = $null
    if ($extensionRoot) {
        $pluginPath = Join-Path $extensionRoot $PluginHrid
        $resolvedRoot = [IO.Path]::GetFullPath($extensionRoot).TrimEnd('\')
        $resolvedPlugin = [IO.Path]::GetFullPath($pluginPath)
        if (-not $resolvedPlugin.StartsWith($resolvedRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Đường dẫn plugin không hợp lệ; hủy thao tác.'
        }
        if (Test-Path -LiteralPath $pluginPath) {
            Remove-Item -LiteralPath $pluginPath -Recurse -Force
            $removedPlugin = $true
        }
        $registryBackup = Remove-PluginRegistryEntry -RegistryPath (Join-Path $extensionRoot 'ExtensionsRegistry.xml')
    }

    $removedLinks = @()
    if ($RemoveLinkFiles) {
        foreach ($path in @($PluginSchLib, $PluginPcbLib)) {
            if (Remove-OnlySymbolicLink -Path $path) { $removedLinks += $path }
        }
    }
    if ($RemoveConfig -and (Test-Path -LiteralPath $LocalConfig)) {
        Remove-Item -LiteralPath $LocalConfig -Force
    }

    return [pscustomobject]@{
        PluginRemoved = $removedPlugin
        RegistryBackup = $registryBackup
        RemovedLinks = $removedLinks
        ConfigRemoved = $RemoveConfig
    }
}

function Show-UninstallUi {
    [System.Windows.Forms.Application]::EnableVisualStyles()
    $form = New-Object Windows.Forms.Form
    $form.Text = 'Gỡ EasyEDALoader khỏi Altium'
    $form.StartPosition = 'CenterScreen'
    $form.Size = New-Object Drawing.Size(690, 350)
    $form.Font = New-Object Drawing.Font('Segoe UI', 9)

    $title = New-Object Windows.Forms.Label
    $title.Text = 'Gỡ EasyEDALoader'
    $title.Font = New-Object Drawing.Font('Segoe UI', 16, [Drawing.FontStyle]::Bold)
    $title.AutoSize = $true
    $title.Location = New-Object Drawing.Point(22, 20)
    $form.Controls.Add($title)

    $description = New-Object Windows.Forms.Label
    $description.Text = "Tool xóa plugin và mục đăng ký trong Altium.`r`nThư viện đích như CustomLib1.SchLib / CustomLib1.PcbLib không bị xóa."
    $description.AutoSize = $true
    $description.Location = New-Object Drawing.Point(25, 60)
    $form.Controls.Add($description)

    $links = New-Object Windows.Forms.CheckBox
    $links.Text = 'Dọn symbolic link cũ EasyEDA.schlib / EasyEDA.pcblib (không xóa thư viện đích)'
    $links.Checked = $true
    $links.AutoSize = $true
    $links.Location = New-Object Drawing.Point(25, 125)
    $form.Controls.Add($links)

    $config = New-Object Windows.Forms.CheckBox
    $config.Text = 'Xóa cấu hình chọn thư viện trên máy này'
    $config.Checked = $true
    $config.AutoSize = $true
    $config.Location = New-Object Drawing.Point(25, 158)
    $form.Controls.Add($config)

    $warning = New-Object Windows.Forms.Label
    $warning.Text = 'Yêu cầu: Altium Designer phải đóng. Registry sẽ được sao lưu trước khi sửa.'
    $warning.ForeColor = [Drawing.Color]::FromArgb(155, 85, 0)
    $warning.AutoSize = $true
    $warning.Location = New-Object Drawing.Point(25, 205)
    $form.Controls.Add($warning)

    $cancel = New-Object Windows.Forms.Button
    $cancel.Text = 'Hủy'
    $cancel.Size = New-Object Drawing.Size(95, 34)
    $cancel.Location = New-Object Drawing.Point(445, 255)
    $form.Controls.Add($cancel)
    $uninstall = New-Object Windows.Forms.Button
    $uninstall.Text = 'Gỡ cài đặt'
    $uninstall.Size = New-Object Drawing.Size(120, 34)
    $uninstall.Location = New-Object Drawing.Point(550, 255)
    $form.Controls.Add($uninstall)
    $cancel.Add_Click({ $form.Close() })
    $uninstall.Add_Click({
        $confirm = [Windows.Forms.MessageBox]::Show(
            'Gỡ EasyEDALoader khỏi Altium? Thư viện đích sẽ được giữ nguyên.',
            'Xác nhận gỡ cài đặt', 'YesNo', 'Warning'
        )
        if ($confirm -ne [Windows.Forms.DialogResult]::Yes) { return }
        try {
            $result = Uninstall-EasyEDALoader -RemoveLinkFiles $links.Checked -RemoveConfig $config.Checked
            $backup = if ($result.RegistryBackup) { "`r`nRegistry backup: $($result.RegistryBackup)" } else { '' }
            [Windows.Forms.MessageBox]::Show("Đã gỡ EasyEDALoader.$backup", 'Hoàn tất', 'OK', 'Information') | Out-Null
            $form.Close()
        } catch {
            [Windows.Forms.MessageBox]::Show($_.Exception.Message, 'Không thể gỡ', 'OK', 'Error') | Out-Null
        }
    })
    [void]$form.ShowDialog()
}

if ($Yes) {
    if (-not (Test-IsAdministrator)) {
        Restart-Elevated -ForwardArguments @('-Yes', '-RemoveLinks', '-RemoveLocalConfig', '-NoGui')
        exit 0
    }
    $result = Uninstall-EasyEDALoader -RemoveLinkFiles $RemoveLinks -RemoveConfig $RemoveLocalConfig
    $result | Format-List
    exit 0
}

if (-not $NoGui) {
    if (-not (Test-IsAdministrator)) {
        Restart-Elevated -ForwardArguments @()
        exit 0
    }
    Show-UninstallUi
}

