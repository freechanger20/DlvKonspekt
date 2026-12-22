[Setup]
AppId={{6E0B6B0E-3B7C-4C9B-9E1C-D1A7C0B5E701}
AppName=DlvKonspekt
AppVersion={#MyVer}
DefaultDirName={localappdata}\Programs\DlvKonspekt
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=DlvKonspekt-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\DlvKonspekt.exe
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
[Languages]
Name: ru; MessagesFile: compiler:Languages\Russian.isl
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
[Files]
Source: dist\DlvKonspekt\*; DestDir: {app}; Flags: recursesubdirs ignoreversion
[Icons]
Name: {autoprograms}\DlvKonspekt; Filename: {app}\DlvKonspekt.exe
Name: {autodesktop}\DlvKonspekt; Filename: {app}\DlvKonspekt.exe
[Run]
Filename: {app}\DlvKonspekt.exe; Description: Запустить DlvKonspekt; Flags: nowait postinstall skipifsilent
