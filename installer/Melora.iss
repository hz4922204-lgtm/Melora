; Melora installer for Inno Setup 6.7.4+
; Build from the repository root with installer\build_installer.ps1.

#define AppName "Melora"
#define AppVersion "1.0.1"
#define AppPublisher "hz4922204-lgtm"
#define AppURL "https://github.com/hz4922204-lgtm/Melora"
#define AppExeName "Melora.exe"
#define DistDir "..\dist\Melora"
#define ReleaseDir "..\release"

[Setup]
AppId={{0187CE2F-E2A9-4ED1-91CC-72E1EAC63CC0}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}/releases
DefaultDirName={localappdata}\Programs\Melora
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#ReleaseDir}
OutputBaseFilename=Melora-Setup
SetupIconFile=..\assets\melora.ico
UninstallDisplayIcon={app}\assets\melora.ico
UninstallDisplayName={#AppName}
LicenseFile=..\LICENSE
VersionInfoVersion=1.0.1.0
VersionInfoTextVersion={#AppVersion}
VersionInfoCompany={#AppPublisher}
VersionInfoDescription=Melora Setup
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
VersionInfoOriginalFileName=Melora-Setup.exe
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousTasks=yes
SetupLogging=yes
MinVersion=10.0

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\uninstall.ps1"
Type: files; Name: "{app}\visualizer.py"
Type: files; Name: "{app}\make_shortcut.vbs"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Excludes: "lrc_cache\*,viz_config.json,lyric_offsets.json,*.log,*.lnk,网易云API.txt,spotify_token.txt"; Flags: ignoreversion recursesubdirs createallsubdirs

[UninstallDelete]
Type: filesandordirs; Name: "{app}\assets"
Type: filesandordirs; Name: "{app}\docs"
Type: filesandordirs; Name: "{app}\_internal"
Type: dirifempty; Name: "{app}"

[Icons]
Name: "{autoprograms}\Melora"; Filename: "{app}\{#AppExeName}"; Parameters: "--gl"; WorkingDir: "{app}"; IconFilename: "{app}\assets\melora.ico"; Comment: "Melora"
Name: "{autodesktop}\Melora"; Filename: "{app}\{#AppExeName}"; Parameters: "--gl"; WorkingDir: "{app}"; IconFilename: "{app}\assets\melora.ico"; Comment: "Melora"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Parameters: "--gl"; Description: "{cm:LaunchProgram,Melora}"; Flags: nowait postinstall skipifsilent

[Code]
procedure StopRunningMelora;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM Melora.exe /F', '',
       SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    StopRunningMelora;
    { Remove the left-over Apps & Features entry from the old IExpress installer. }
    RegDeleteKeyIncludingSubkeys(HKCU,
      'Software\Microsoft\Windows\CurrentVersion\Uninstall\Melora');
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    StopRunningMelora;
    if not UninstallSilent then
    begin
      if MsgBox('是否同时删除 Melora 的本地数据（缓存、配置和令牌）？' + #13#10 +
                'Also remove local Melora data (cache, config, tokens)?',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      begin
        DelTree(ExpandConstant('{app}\lrc_cache'), True, True, True);
        DeleteFile(ExpandConstant('{app}\viz_config.json'));
        DeleteFile(ExpandConstant('{app}\lyric_offsets.json'));
        DeleteFile(ExpandConstant('{app}\网易云API.txt'));
        DeleteFile(ExpandConstant('{app}\spotify_token.txt'));
      end;
    end;
  end;
end;
