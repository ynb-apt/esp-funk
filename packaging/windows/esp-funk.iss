; Installer for Windows, made with Inno Setup 6: iscc /DVersion=1.0.0 packaging\windows\esp-funk.iss
#define Page "https://github.com/ynb-apt/esp-funk"

[Setup]
AppId={{6E1E6C0B-58C5-4B7D-9C5B-0B6A3C1D8F27}
AppName=ESP-Funk
AppVersion={#Version}
AppVerName=ESP-Funk {#Version}
AppPublisher=ynb-apt
AppPublisherURL={#Page}
AppSupportURL={#Page}/issues
AppUpdatesURL={#Page}/releases
VersionInfoVersion={#Version}
DefaultDirName={autopf}\ESP-Funk
DisableProgramGroupPage=yes
DisableDirPage=auto
; for the current user only, unless "for all users" is chosen: that needs no administrator
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SourceDir=..\..
OutputDir=dist
OutputBaseFilename=ESP-Funk-Windows-Setup
SetupIconFile=build\icons\esp-funk.ico
UninstallDisplayIcon={app}\esp-funk.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "build\package\esp-funk\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\ESP-Funk"; Filename: "{app}\esp-funk.exe"
Name: "{autodesktop}\ESP-Funk"; Filename: "{app}\esp-funk.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\esp-funk.exe"; Description: "{cm:LaunchProgram,ESP-Funk}"; Flags: nowait postinstall skipifsilent
