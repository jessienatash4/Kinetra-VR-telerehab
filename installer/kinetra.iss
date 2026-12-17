; Inno Setup 6 - installer Kinetra (gratis). Dibangun oleh installer\build_windows.bat
#define AppName "Kinetra"
#define AppVersion "1.0.0"
#ifndef DistDir
  #define DistDir "..\dist\Kinetra"
#endif

[Setup]
AppId={{6F1B6D52-5A8E-4C73-9B0E-4E1D3A6B7C21}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Klaster K7 DTK
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputDir=Output
OutputBaseFilename=Kinetra-Setup
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
UninstallDisplayName={#AppName}

[Tasks]
Name: "desktopicon"; Description: "Buat ikon di Desktop"; GroupDescription: "Pintasan:"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Kinetra"; Filename: "{app}\Kinetra.exe"
Name: "{group}\Kinetra (mode demo, tanpa webcam)"; Filename: "{app}\Kinetra.exe"; Parameters: "--demo"
Name: "{autodesktop}\Kinetra"; Filename: "{app}\Kinetra.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Kinetra.exe"; Description: "Jalankan Kinetra sekarang"; Flags: nowait postinstall skipifsilent
