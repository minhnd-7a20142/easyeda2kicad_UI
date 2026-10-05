#define MyAppName "EasyEDALoader for Altium"
#define MyAppPublisher "EasyEDALoader contributors"
#define MyAppVersion GetEnv("EASYEDA_LOADER_VERSION")
#define MyAppNumericVersion GetEnv("EASYEDA_LOADER_NUMERIC_VERSION")

[Setup]
AppId={{A79B6A7B-B87E-45CF-A9D1-D8033D31D4E5}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\EasyEDALoader for Altium
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\release
OutputBaseFilename=EasyEDALoader-Setup-{#MyAppVersion}
VersionInfoVersion={#MyAppNumericVersion}
VersionInfoProductVersion={#MyAppNumericVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\vendor\EasyEDALoader\LICENSE
UninstallDisplayIcon={app}\plugin-dist\EasyEDA-Loader.dll
CloseApplications=yes
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\plugin-dist\EasyEDA-Loader.dll"; DestDir: "{app}\plugin-dist"; Flags: ignoreversion
Source: "..\plugin-dist\EasyEDA-Loader.dll.config"; DestDir: "{app}\plugin-dist"; Flags: ignoreversion
Source: "..\plugin-dist\EasyEDA-Loader.Ins"; DestDir: "{app}\plugin-dist"; Flags: ignoreversion
Source: "..\plugin-dist\EasyEDA-Loader.rcs"; DestDir: "{app}\plugin-dist"; Flags: ignoreversion
Source: "..\plugin-dist\Newtonsoft.Json.dll"; DestDir: "{app}\plugin-dist"; Flags: ignoreversion
Source: "..\plugin-dist\Microsoft.Bcl.AsyncInterfaces.dll"; DestDir: "{app}\plugin-dist"; Flags: ignoreversion
Source: "..\tools\Install-EasyEDALoader.ps1"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\tools\Library-Link-Manager.ps1"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\tools\Uninstall-EasyEDALoader.ps1"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\EASYEDALOADER_INSTALLER_README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\vendor\EasyEDALoader\LICENSE"; DestDir: "{app}"; DestName: "LICENSE-GPL-3.0.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\Chọn thư viện đích"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\tools\Library-Link-Manager.ps1"""; WorkingDir: "{app}"
Name: "{group}\Cài lại EasyEDALoader"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\tools\Install-EasyEDALoader.ps1"""; WorkingDir: "{app}"
Name: "{group}\Hướng dẫn"; Filename: "{app}\EASYEDALOADER_INSTALLER_README.md"
Name: "{group}\Gỡ cài đặt"; Filename: "{uninstallexe}"

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\tools\Uninstall-EasyEDALoader.ps1"" -Yes -RemoveLinks -RemoveLocalConfig -NoGui"; Flags: runhidden waituntilterminated; RunOnceId: "RemoveAltiumPlugin"; Check: ShouldUninstallPlugin

[Code]
var
  DryRunInstall: Boolean;

function IsDryRunInstall: Boolean;
begin
  Result := DryRunInstall;
end;

function ShouldUninstallPlugin: Boolean;
begin
  Result := not FileExists(ExpandConstant('{app}\installer-dry-run.marker'));
end;

function InitializeSetup: Boolean;
begin
  DryRunInstall := CompareText(ExpandConstant('{param:DRYRUN|0}'), '1') = 0;
  Result := True;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  ScriptPath: String;
  Arguments: String;
begin
  if CurStep <> ssPostInstall then
    Exit;

  ScriptPath := ExpandConstant('{app}\tools\Install-EasyEDALoader.ps1');
  Arguments := '-NoProfile -ExecutionPolicy Bypass -File "' + ScriptPath + '"';
  if DryRunInstall then
  begin
    SaveStringToFile(ExpandConstant('{app}\installer-dry-run.marker'), 'dry-run', False);
    Arguments := Arguments + ' -DryRun -SkipLibrarySelection';
  end;

  if (not Exec('powershell.exe', Arguments, ExpandConstant('{app}'), SW_HIDE,
    ewWaitUntilTerminated, ResultCode)) or (ResultCode <> 0) then
  begin
    RaiseException('Không thể cài EasyEDALoader vào Altium. Xem log Setup để biết chi tiết.');
  end;
end;
