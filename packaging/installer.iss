; Inno Setup script for VR Auto-Config. Built by packaging\build.cmd.
; Installs for the current user only, so it needs no admin prompt.
#define AppName "VR Auto-Config"
; The version comes from app\vrautoconfig\__init__.py: build.cmd passes /DAppVersion=...
#ifndef AppVersion
  #error Build with packaging\build.cmd, which passes the version.
#endif
#define AppExe "VRAutoConfig.exe"

[Setup]
AppId={{6B1E4C2A-7F3D-4A8E-9C51-2D0F8B7A3E64}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Jcedwar61
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=VRAutoConfig-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppExe}
SetupIconFile=app.ico
; Close a running copy before installing or uninstalling (the app holds this mutex).
AppMutex=VRAutoConfigSingleInstance
CloseApplications=yes
; Your reports in %LOCALAPPDATA%\VRAutoConfig are kept on uninstall.

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Files]
Source: "..\dist\VRAutoConfig\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; The app writes this "Start with Windows" value itself; uninstall removes it.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "VRAutoConfig"; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\{#AppExe}"; Description: "Open {#AppName}"; Flags: nowait postinstall skipifsilent
