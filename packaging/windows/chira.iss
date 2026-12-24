; Chira Launcher's installer (Inno Setup 6), made by build.ps1. For the current user only: no administrator question;
; everything is in %LOCALAPPDATA%\Programs\Chira Launcher. The library, settings, covers and save backups are elsewhere
; (%APPDATA%\chira, %LOCALAPPDATA%\chira); an uninstall leaves them there.
#ifndef Version
  #error run build.ps1
#endif

[Setup]
AppId={{CD1D2941-147E-460F-A478-1EF15AB16A51}
AppName=Chira Launcher
AppVersion={#Version}
AppPublisher=malnon-labs
AppPublisherURL=https://github.com/malnon-labs/chira-launcher
AppSupportURL=https://github.com/malnon-labs/chira-launcher/issues
DefaultDirName={autopf}\Chira Launcher
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=auto
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputBaseFilename=Chira_Launcher-{#Version}-x86_64-setup
SetupIconFile=chira.ico
UninstallDisplayIcon={app}\chira.exe
UninstallDisplayName=Chira Launcher
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
; the [Code] below waits for Chira itself; games it started must not be closed
CloseApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "ko"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "{#From}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Chira Launcher"; Filename: "{app}\chira.exe"; WorkingDir: "{app}"; AppUserModelID: "malnon-labs.chira"
Name: "{autodesktop}\Chira Launcher"; Filename: "{app}\chira.exe"; WorkingDir: "{app}"; AppUserModelID: "malnon-labs.chira"; Tasks: desktopicon

[Run]
Filename: "{app}\chira.exe"; Description: "{cm:LaunchProgram,Chira Launcher}"; Flags: nowait postinstall skipifsilent
; Chira's own "Install and restart"
Filename: "{app}\chira.exe"; Flags: nowait; Check: Relaunch

[Code]
{ An update leaves no file of the old version behind, but must not leave the PC without a working Chira either: the
  old version is moved aside first, deleted once the new one is complete, and put back if it is not. }
var Aside, Complete: Boolean;

function App(Name: String): String;
begin
  Result := ExpandConstant('{app}\') + Name;
end;

function Relaunch: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;

function Closed(Seconds: Integer): Boolean;       { Chira holds this mutex while it runs }
var I: Integer;
begin
  I := 0;
  while CheckForMutexes('Global\ChiraLauncherRunning') and (I < Seconds * 4) do begin
    Sleep(250);
    I := I + 1;
  end;
  Result := not CheckForMutexes('Global\ChiraLauncherRunning');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not Closed(20) then begin
    Result := SetupMessage(msgSetupAppRunningError);
    StringChangeEx(Result, '%1', 'Chira Launcher', True);
    exit;
  end;
  if not (FileExists(App('unins000.exe')) and FileExists(App('chira.exe')) and DirExists(App('_internal'))) then
    exit;                     { a new installation }
  DelTree(App('_internal.old'), True, True, True);
  DeleteFile(App('chira.exe.old'));
  if RenameFile(App('_internal'), App('_internal.old')) then begin
    Aside := RenameFile(App('chira.exe'), App('chira.exe.old'));
    if not Aside then
      RenameFile(App('_internal.old'), App('_internal'));
  end;
  if not Aside then
    Result := SetupMessage(msgSetupAborted);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then begin
    Complete := True;
    if Aside then begin
      DelTree(App('_internal.old'), True, True, True);
      DeleteFile(App('chira.exe.old'));
    end;
  end;
end;

procedure DeinitializeSetup;
var Code: Integer;
begin
  if Aside and not Complete then begin
    DelTree(App('_internal'), True, True, True);
    DeleteFile(App('chira.exe'));
    RenameFile(App('_internal.old'), App('_internal'));
    RenameFile(App('chira.exe.old'), App('chira.exe'));
    if Relaunch then
      Exec(App('chira.exe'), '', ExpandConstant('{app}'), SW_SHOWNORMAL, ewNoWait, Code);
  end;
end;

function InitializeUninstall: Boolean;
var Text: String;
begin
  Result := Closed(3);
  while not Result do begin
    Text := SetupMessage(msgUninstallAppRunningError);
    StringChangeEx(Text, '%1', 'Chira Launcher', True);
    if SuppressibleMsgBox(Text, mbError, MB_OKCANCEL, IDCANCEL) <> IDOK then
      exit;
    Result := Closed(1);
  end;
end;
