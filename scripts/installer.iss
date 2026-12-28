; Builds only from the audited ZIP extracted into a new staging directory.
; The installer and uninstaller own the program files, never the research library.
[Setup]
AppId=io.github.zergling900.ailab3
AppName=AILab
AppVersion={#ReleaseVersion}
VersionInfoVersion={#ReleaseVersion}.0
DefaultDirName={localappdata}\Programs\AILab
UsePreviousAppDir=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=no
RestartApplications=no
UninstallDisplayIcon={app}\AILab.exe
SetupIconFile=icon.ico
OutputDir=.
OutputBaseFilename={#ReleaseName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "AILab\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\AILab\AILab"; Filename: "{app}\AILab.exe"; WorkingDir: "{app}"
Name: "{userprograms}\AILab\AILab Guide"; Filename: "{app}\开始使用.html"

[Run]
Filename: "{app}\AILab.exe"; Description: "Start AILab"; Flags: nowait postinstall skipifsilent unchecked runascurrentuser

[Code]
var
  LegacyHash: String;

{ Retain the existing registration and profile. A portable, unregistered
  directory, or a changed binary, must not be treated as an installed copy. }
function RegisteredLegacyBinary: Boolean;
var
  Location, OldExe, Hash: String;
  Manifest: AnsiString;
begin
  Result := False;
  if not RegQueryStringValue(HKCU,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\io.github.zergling900.ailab3_is1',
    'InstallLocation', Location) then Exit;
  if not SameText(AddBackslash(Location), AddBackslash(ExpandConstant('{app}'))) then Exit;
  OldExe := ExpandConstant('{app}\AILab3.exe');
  if not FileExists(OldExe) then Exit;
  if not LoadStringFromFile(ExpandConstant('{app}\manifest.json'), Manifest) then Exit;
  Hash := Lowercase(GetSHA256OfFile(OldExe));
  Result := Pos('"AILab3.exe": "' + Hash + '"', String(Manifest)) > 0;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  OldExe, OldMenu: String;
begin
  OldExe := ExpandConstant('{app}\AILab3.exe');
  if CurStep = ssInstall then begin
    if RegisteredLegacyBinary then LegacyHash := GetSHA256OfFile(OldExe);
  end else if (CurStep = ssPostInstall) and (LegacyHash <> '') then begin
    { Retire only files managed by the previous setup, after the new program is present. }
    if not FileExists(OldExe) then Exit;
    if not SameText(GetSHA256OfFile(OldExe), LegacyHash) then Exit;
    OldMenu := ExpandConstant('{userprograms}\AILab3');
    DeleteFile(OldMenu + '\AILab3.lnk');
    DeleteFile(OldMenu + '\AILab3 Guide.lnk');
    RemoveDir(OldMenu);
    if not DeleteFile(OldExe) then Log('The previous executable is still in use.');
  end;
end;
