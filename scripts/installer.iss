; Builds only from the audited ZIP extracted into a new staging directory.
; The installer and uninstaller own the program files, never the research library.
[Setup]
AppId=io.github.zergling900.ailab3
AppName=AILab3
AppVersion={#ReleaseVersion}
VersionInfoVersion={#ReleaseVersion}.0
DefaultDirName={localappdata}\Programs\AILab3
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=no
RestartApplications=no
UninstallDisplayIcon={app}\AILab3.exe
SetupIconFile=icon.ico
OutputDir=.
OutputBaseFilename={#ReleaseName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "AILab3\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\AILab3\AILab3"; Filename: "{app}\AILab3.exe"; WorkingDir: "{app}"
Name: "{userprograms}\AILab3\AILab3 Guide"; Filename: "{app}\开始使用.html"

[Run]
Filename: "{app}\AILab3.exe"; Description: "Start AILab3"; Flags: nowait postinstall skipifsilent unchecked runascurrentuser
