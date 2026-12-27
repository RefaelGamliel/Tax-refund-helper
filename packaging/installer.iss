; Inno Setup script. Installs for the current user only, so no administrator is needed.
#define App "Tofes135"
#define AppName "כלי עזר להכנת טופס 135"
#ifndef Version
  #define Version "0.1.4"
#endif

[Setup]
AppId={{6E0A3B0E-2C53-4C8F-9B5B-135135135135}
AppName={#AppName}
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\{#App}
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename={#App}-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#App}.exe
LicenseFile=terms.txt
SetupIconFile=..\webapp\static\icon.ico

[Languages]
Name: "hebrew"; MessagesFile: "compiler:Languages\Hebrew.isl"

[Files]
Source: "dist\{#App}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\browser"

[Icons]
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#App}.exe"
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#App}.exe"

[Run]
Filename: "{app}\{#App}.exe"; Description: "הפעלת הכלי"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#App}.exe"; Parameters: "--after-update"; Flags: nowait skipifnotsilent; Check: IsUpdate

[Code]
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:update|0}') = '1';
end;
