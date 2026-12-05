; Instalador do NexXML (Inno Setup 6). Instala por usuário, sem pedir administrador.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6E2B1F0C-8E4D-4C3B-9A51-1F7C2D9B5E40}
AppName=NexXML
AppVersion={#AppVersion}
AppVerName=NexXML {#AppVersion}
AppPublisher=Bezratech
AppPublisherURL=https://www.bezratech.com.br/nexxml
AppSupportURL=https://github.com/Davibzf/NexXML/issues
DefaultDirName={localappdata}\Programs\NexXML
DefaultGroupName=NexXML
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\output
OutputBaseFilename=NexXML-Setup
SetupIconFile=..\nexxml\assets\nexxml.ico
UninstallDisplayIcon={app}\NexXML.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "..\dist\NexXML\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\NexXML"; Filename: "{app}\NexXML.exe"
Name: "{autodesktop}\NexXML"; Filename: "{app}\NexXML.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NexXML.exe"; Description: "Abrir o NexXML"; Flags: nowait postinstall skipifsilent
