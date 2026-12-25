; The Windows installer. packaging/build.py says how to build it.
; It installs for the current user only, so Windows doesn't ask for an administrator.
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{6B0E0F7B-2F0B-4C53-9C1C-3B0B6D1D7A52}
AppName=ROSE
AppVersion={#Version}
AppPublisher=ROSE
AppPublisherURL=https://github.com/MSN-2007/ROSE
PrivilegesRequired=lowest
DefaultDirName={autopf}\ROSE
DisableDirPage=auto
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
SetupIconFile=..\config\rose.ico
UninstallDisplayIcon={app}\config\rose.ico
OutputDir=..\build
OutputBaseFilename=ROSE-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no

[InstallDelete]
; a clean Python each time, so packages of two versions never mix
Type: filesandordirs; Name: "{app}\python"

[Files]
Source: "..\build\rose\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Tasks]
Name: desktopicon; Description: "Put ROSE on the desktop"

[Icons]
Name: "{autoprograms}\ROSE"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\config\rose.ico"
Name: "{autodesktop}\ROSE"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\config\rose.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\main.py"""; WorkingDir: "{app}"; Description: "Start ROSE"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Conversations, notes and settings stay. Only what ROSE can download again goes.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\actions"
Type: filesandordirs; Name: "{app}\connectors"
Type: filesandordirs; Name: "{app}\core"
Type: filesandordirs; Name: "{app}\dashboard"
Type: filesandordirs; Name: "{app}\rose_platform"

[Registry]
; "Start with this computer" writes this; it must not outlive ROSE
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "ProjectROSE"; Flags: uninsdeletevalue
