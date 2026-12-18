[Setup]
AppName=WhiteLauncher
AppVersion=1.0
DefaultDirName={autopf}\WhiteLauncher
DefaultGroupName=WhiteLauncher
OutputDir=installer_out
OutputBaseFilename=WhiteLauncher_Setup
SetupIconFile=app_icon.ico
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Files]
Source: "dist\WhiteLauncher.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "app_icon.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\WhiteLauncher"; Filename: "{app}\WhiteLauncher.exe"; IconFilename: "{app}\app_icon.ico"
Name: "{autodesktop}\WhiteLauncher"; Filename: "{app}\WhiteLauncher.exe"; IconFilename: "{app}\app_icon.ico"

[Run]
Filename: "{app}\WhiteLauncher.exe"; Description: "تشغيل WhiteLauncher"; Flags: nowait postinstall skipifsilent