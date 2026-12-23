; Installs for the current user, without administrator rights
[Setup]
AppId=radiofoundry-soundcard
AppName=RadioFoundry sound card
AppVersion={#Version}
AppPublisher=RadioFoundry sound card authors
DefaultDirName={localappdata}\Programs\rfsound
DisableProgramGroupPage=yes
DisableDirPage=yes
DefaultGroupName=RadioFoundry sound card
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=radiofoundry-soundcard_{#Version}_setup
WizardStyle=modern

[Files]
Source: "..\dist\rfsound\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\README.md"; DestDir: "{app}"

[Icons]
Name: "{group}\Start RadioFoundry sound card"; Filename: "{app}\rfsoundw.exe"; Parameters: "run"
Name: "{group}\Stop RadioFoundry sound card"; Filename: "{app}\rfsoundw.exe"; Parameters: "stop"
Name: "{group}\Status"; Filename: "{cmd}"; Parameters: "/k ""{app}\rfsound.exe"" status"
Name: "{group}\Settings"; Filename: "{app}\rfsoundw.exe"; Parameters: "config --edit"; Comment: "Opens the settings file in Notepad"
Name: "{userstartup}\RadioFoundry sound card"; Filename: "{app}\rfsoundw.exe"; Parameters: "run"

[Run]
Filename: "https://vb-audio.com/Cable/"; Description: "Open the VB-CABLE page (donationware by VB-Audio; rfsound needs it)"; Flags: postinstall shellexec skipifsilent; Check: not CableInstalled
Filename: "{app}\rfsoundw.exe"; Parameters: "run"; Description: "Start now"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\rfsoundw.exe"; Parameters: "stop"; RunOnceId: "stop"

[Code]
function CableInstalled: Boolean;
begin
  Result := RegKeyExists(HKLM, 'SYSTEM\CurrentControlSet\Services\VBAudioVACMME');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  if FileExists(ExpandConstant('{app}\rfsoundw.exe')) then
    Exec(ExpandConstant('{app}\rfsoundw.exe'), 'stop', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;
