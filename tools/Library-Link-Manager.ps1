#Requires -Version 5.1
[CmdletBinding()]
param(
    [string]$SchLib,
    [string]$PcbLib,
    [switch]$Apply,
    [switch]$Reset,
    [switch]$NoGui
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$ConfigDir = Join-Path $env:LOCALAPPDATA 'EasyEDALoader'
$ConfigPath = Join-Path $ConfigDir 'library-paths.json'
$PluginLibraryDir = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'AltiumEE'
$PluginSchLib = Join-Path $PluginLibraryDir 'EasyEDA.schlib'
$PluginPcbLib = Join-Path $PluginLibraryDir 'EasyEDA.pcblib'

function Resolve-RequiredLibrary {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Extension,
        [Parameter(Mandatory)][string]$Label
    )
    if ([string]::IsNullOrWhiteSpace($Path)) { throw "Chưa chọn $Label." }
    $item = Get-Item -LiteralPath $Path -ErrorAction Stop
    if ($item.PSIsContainer) { throw "$Label phải là một file, không phải thư mục." }
    if ($item.Extension -ine $Extension) { throw "$Label phải có phần mở rộng $Extension." }
    return $item.FullName
}

function Test-IsSymbolicLink {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    return (Get-Item -LiteralPath $Path -Force).LinkType -eq 'SymbolicLink'
}

function Restore-LegacyDefaultFile {
    param([Parameter(Mandatory)][string]$AliasPath)
    if (Test-Path -LiteralPath $AliasPath) {
        if (-not (Test-IsSymbolicLink -Path $AliasPath)) { return }
        Remove-Item -LiteralPath $AliasPath -Force
    }

    $filename = [IO.Path]::GetFileName($AliasPath)
    $latest = Get-ChildItem -LiteralPath $PluginLibraryDir -Filter "$filename.before-link.*.bak" -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($latest) { Move-Item -LiteralPath $latest.FullName -Destination $AliasPath }
}

function Remove-LegacyLinks {
    $hasLegacyLink = (Test-IsSymbolicLink -Path $PluginSchLib) -or (Test-IsSymbolicLink -Path $PluginPcbLib)
    if (-not $hasLegacyLink) { return }
    if (Get-Process -Name 'X2' -ErrorAction SilentlyContinue) {
        throw 'Altium Designer đang chạy. Hãy lưu công việc, đóng Altium rồi áp dụng lại để gỡ liên kết cũ an toàn.'
    }
    New-Item -ItemType Directory -Path $PluginLibraryDir -Force | Out-Null
    Restore-LegacyDefaultFile -AliasPath $PluginSchLib
    Restore-LegacyDefaultFile -AliasPath $PluginPcbLib
}

function Save-Selection {
    param([string]$SchPath, [string]$PcbPath)
    $resolvedSch = Resolve-RequiredLibrary -Path $SchPath -Extension '.SchLib' -Label 'SchLib'
    $resolvedPcb = Resolve-RequiredLibrary -Path $PcbPath -Extension '.PcbLib' -Label 'PcbLib'

    Remove-LegacyLinks
    New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null
    [ordered]@{
        schlib = $resolvedSch
        pcblib = $resolvedPcb
        updatedAt = (Get-Date).ToString('o')
    } | ConvertTo-Json | Set-Content -LiteralPath $ConfigPath -Encoding UTF8
    return [pscustomobject]@{ SchLib = $resolvedSch; PcbLib = $resolvedPcb }
}

function Reset-Selection {
    Remove-LegacyLinks
    if (Test-Path -LiteralPath $ConfigPath) { Remove-Item -LiteralPath $ConfigPath -Force }
}

function Read-SavedSelection {
    $defaults = [ordered]@{ schlib = ''; pcblib = '' }
    if (Test-Path -LiteralPath $ConfigPath) {
        try {
            $saved = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json
            $defaults.schlib = [string]$saved.schlib
            $defaults.pcblib = [string]$saved.pcblib
        } catch { }
    }
    return $defaults
}

function Get-CurrentText {
    $saved = Read-SavedSelection
    if (-not $saved.schlib -and -not $saved.pcblib) { return 'Chưa có cấu hình; plugin sẽ dùng thư viện EasyEDA mặc định trong Documents\AltiumEE.' }
    return "Cấu hình hiện tại:`r`nSchLib: $($saved.schlib)`r`nPcbLib: $($saved.pcblib)"
}

function Show-LibraryManager {
    [System.Windows.Forms.Application]::EnableVisualStyles()
    $saved = Read-SavedSelection
    if ($SchLib) { $saved.schlib = $SchLib }
    if ($PcbLib) { $saved.pcblib = $PcbLib }

    $form = New-Object Windows.Forms.Form
    $form.Text = 'EasyEDALoader - Chọn thư viện đích'
    $form.StartPosition = 'CenterScreen'
    $form.Size = New-Object Drawing.Size(820, 430)
    $form.MinimumSize = New-Object Drawing.Size(760, 430)
    $form.Font = New-Object Drawing.Font('Segoe UI', 9)

    $title = New-Object Windows.Forms.Label
    $title.Text = 'Chọn thư viện Altium mà EasyEDALoader sẽ cập nhật'
    $title.Font = New-Object Drawing.Font('Segoe UI', 15, [Drawing.FontStyle]::Bold)
    $title.AutoSize = $true
    $title.Location = New-Object Drawing.Point(20, 18)
    $form.Controls.Add($title)

    $info = New-Object Windows.Forms.Label
    $info.Text = "Plugin đọc trực tiếp hai đường dẫn đã chọn từ:`r`n$ConfigPath`r`nKhông dùng symbolic link. Hãy đóng Altium trước khi đổi thư viện."
    $info.AutoSize = $true
    $info.ForeColor = [Drawing.Color]::FromArgb(70, 70, 70)
    $info.Location = New-Object Drawing.Point(23, 58)
    $form.Controls.Add($info)

    $schLabel = New-Object Windows.Forms.Label
    $schLabel.Text = 'SchLib đích:'
    $schLabel.AutoSize = $true
    $schLabel.Location = New-Object Drawing.Point(22, 138)
    $form.Controls.Add($schLabel)
    $schText = New-Object Windows.Forms.TextBox
    $schText.Text = $saved.schlib
    $schText.Location = New-Object Drawing.Point(120, 134)
    $schText.Size = New-Object Drawing.Size(570, 24)
    $schText.Anchor = 'Top,Left,Right'
    $form.Controls.Add($schText)
    $schBrowse = New-Object Windows.Forms.Button
    $schBrowse.Text = 'Chọn...'
    $schBrowse.Location = New-Object Drawing.Point(700, 132)
    $schBrowse.Size = New-Object Drawing.Size(82, 28)
    $schBrowse.Anchor = 'Top,Right'
    $form.Controls.Add($schBrowse)

    $pcbLabel = New-Object Windows.Forms.Label
    $pcbLabel.Text = 'PcbLib đích:'
    $pcbLabel.AutoSize = $true
    $pcbLabel.Location = New-Object Drawing.Point(22, 181)
    $form.Controls.Add($pcbLabel)
    $pcbText = New-Object Windows.Forms.TextBox
    $pcbText.Text = $saved.pcblib
    $pcbText.Location = New-Object Drawing.Point(120, 177)
    $pcbText.Size = New-Object Drawing.Size(570, 24)
    $pcbText.Anchor = 'Top,Left,Right'
    $form.Controls.Add($pcbText)
    $pcbBrowse = New-Object Windows.Forms.Button
    $pcbBrowse.Text = 'Chọn...'
    $pcbBrowse.Location = New-Object Drawing.Point(700, 175)
    $pcbBrowse.Size = New-Object Drawing.Size(82, 28)
    $pcbBrowse.Anchor = 'Top,Right'
    $form.Controls.Add($pcbBrowse)

    $current = New-Object Windows.Forms.Label
    $current.Text = Get-CurrentText
    $current.AutoSize = $true
    $current.Location = New-Object Drawing.Point(23, 225)
    $current.ForeColor = [Drawing.Color]::FromArgb(35, 80, 120)
    $form.Controls.Add($current)

    $closeButton = New-Object Windows.Forms.Button
    $closeButton.Text = 'Đóng'
    $closeButton.Size = New-Object Drawing.Size(90, 34)
    $closeButton.Location = New-Object Drawing.Point(390, 330)
    $closeButton.Anchor = 'Bottom,Right'
    $form.Controls.Add($closeButton)
    $resetButton = New-Object Windows.Forms.Button
    $resetButton.Text = 'Dùng mặc định'
    $resetButton.Size = New-Object Drawing.Size(130, 34)
    $resetButton.Location = New-Object Drawing.Point(495, 330)
    $resetButton.Anchor = 'Bottom,Right'
    $form.Controls.Add($resetButton)
    $applyButton = New-Object Windows.Forms.Button
    $applyButton.Text = 'Lưu thư viện đích'
    $applyButton.Size = New-Object Drawing.Size(145, 34)
    $applyButton.Location = New-Object Drawing.Point(637, 330)
    $applyButton.Anchor = 'Bottom,Right'
    $form.Controls.Add($applyButton)

    $chooseFile = {
        param($textBox, $filter)
        $dialog = New-Object Windows.Forms.OpenFileDialog
        $dialog.Filter = $filter
        $dialog.CheckFileExists = $true
        if ($textBox.Text -and (Test-Path -LiteralPath $textBox.Text)) {
            $dialog.InitialDirectory = Split-Path $textBox.Text -Parent
            $dialog.FileName = Split-Path $textBox.Text -Leaf
        }
        if ($dialog.ShowDialog() -eq [Windows.Forms.DialogResult]::OK) { $textBox.Text = $dialog.FileName }
    }
    $schBrowse.Add_Click({ & $chooseFile $schText 'Altium Schematic Library (*.SchLib)|*.SchLib' })
    $pcbBrowse.Add_Click({ & $chooseFile $pcbText 'Altium PCB Library (*.PcbLib)|*.PcbLib' })
    $closeButton.Add_Click({ $form.Close() })
    $applyButton.Add_Click({
        try {
            [void](Save-Selection -SchPath $schText.Text -PcbPath $pcbText.Text)
            $current.Text = Get-CurrentText
            [Windows.Forms.MessageBox]::Show('Đã lưu thư viện đích. Mở lại Altium để sử dụng.', 'Hoàn tất', 'OK', 'Information') | Out-Null
        } catch {
            [Windows.Forms.MessageBox]::Show($_.Exception.Message, 'Không thể áp dụng', 'OK', 'Error') | Out-Null
        }
    })
    $resetButton.Add_Click({
        if ([Windows.Forms.MessageBox]::Show('Xóa cấu hình và dùng lại thư viện EasyEDA mặc định?', 'Xác nhận', 'YesNo', 'Question') -ne [Windows.Forms.DialogResult]::Yes) { return }
        try {
            Reset-Selection
            $schText.Text = ''
            $pcbText.Text = ''
            $current.Text = Get-CurrentText
            [Windows.Forms.MessageBox]::Show('Đã chuyển về thư viện mặc định.', 'Hoàn tất', 'OK', 'Information') | Out-Null
        } catch {
            [Windows.Forms.MessageBox]::Show($_.Exception.Message, 'Không thể đặt lại', 'OK', 'Error') | Out-Null
        }
    })
    [void]$form.ShowDialog()
}

if ($Apply) {
    $result = Save-Selection -SchPath $SchLib -PcbPath $PcbLib
    Write-Host "Đã lưu SchLib: $($result.SchLib)"
    Write-Host "Đã lưu PcbLib: $($result.PcbLib)"
    exit 0
}

if ($Reset) {
    Reset-Selection
    Write-Host 'Đã chuyển EasyEDALoader về thư viện mặc định.'
    exit 0
}

if (-not $NoGui) { Show-LibraryManager }
