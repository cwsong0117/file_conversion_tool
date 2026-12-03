; Inno Setup script for File Conversion Tool
; Build:  ISCC.exe packaging\installer.iss   (after PyInstaller created dist\FileConversionTool)

#define MyAppName "File Conversion Tool"
#define MyAppVersion "1.5.0"
#define MyAppPublisher "File Conversion Tool"
#define MyAppExeName "FileConversionTool.exe"
#define MyEditorName "PDF Editor"
#define MyEditorExeName "PDFEditor.exe"
#define SourceDir "..\dist\FileConversionTool"

[Setup]
AppId={{8C6F7E9A-3B2D-4E51-9A0C-6F1D2B7E4A31}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Installs for the current user without administrator rights by default;
; the user can choose "Install for all users" (requires admin) on the first page.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist\installer
OutputBaseFilename=FileConversionTool-Setup-{#MyAppVersion}
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
WizardStyle=modern
WizardImageFile=..\assets\wizard_large_100.bmp,..\assets\wizard_large_200.bmp
WizardSmallImageFile=..\assets\wizard_small_100.bmp,..\assets\wizard_small_200.bmp
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
AppMutex=FileConversionToolRunning,FileConversionToolPDFEditorRunning
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppName}
VersionInfoDescription={#MyAppName} Setup
VersionInfoCompany={#MyAppPublisher}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "desktopicon_editor"; Description: "Create a desktop shortcut for {#MyEditorName}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "contextmenu"; Description: "Add ""Convert with File Conversion Tool"" to the right-click menu of files"; GroupDescription: "Windows integration:"
Name: "pdfcontext"; Description: "Add ""Edit with {#MyEditorName}"" to the right-click menu of PDF files"; GroupDescription: "Windows integration:"
Name: "sendto"; Description: "Add {#MyAppName} to the Explorer ""Send to"" menu"; GroupDescription: "Windows integration:"

[InstallDelete]
; Upgrades start from a clean library folder, so files of older versions can never linger or conflict.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\packaging\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\docs\USER_GUIDE.md"; DestDir: "{app}"; DestName: "User Guide.md"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Comment: "Convert images, documents, audio, video and more"
Name: "{autoprograms}\{#MyEditorName}"; Filename: "{app}\{#MyEditorExeName}"; Comment: "Edit text, add pictures and signatures, annotate and organise PDF pages"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{autodesktop}\{#MyEditorName}"; Filename: "{app}\{#MyEditorExeName}"; Tasks: desktopicon_editor
Name: "{usersendto}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: sendto

[Registry]
; Right-click menu entry for every file type (Windows 11: under "Show more options").
Root: HKA; Subkey: "Software\Classes\*\shell\FileConversionTool"; ValueType: string; ValueName: ""; ValueData: "Convert with {#MyAppName}"; Flags: uninsdeletekey; Tasks: contextmenu
Root: HKA; Subkey: "Software\Classes\*\shell\FileConversionTool"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\{#MyAppExeName}"",0"; Tasks: contextmenu
Root: HKA; Subkey: "Software\Classes\*\shell\FileConversionTool\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: contextmenu

; "Edit with PDF Editor" in the right-click menu of PDF files.
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.pdf\shell\PDFEditor"; ValueType: string; ValueName: ""; ValueData: "Edit with {#MyEditorName}"; Flags: uninsdeletekey; Tasks: pdfcontext
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.pdf\shell\PDFEditor"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\{#MyEditorExeName}"",0"; Tasks: pdfcontext
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.pdf\shell\PDFEditor\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyEditorExeName}"" ""%1"""; Tasks: pdfcontext

; Lists PDF Editor under "Open with" for PDF files (it never becomes the default program on its own).
Root: HKA; Subkey: "Software\Classes\Applications\{#MyEditorExeName}"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#MyEditorName}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Applications\{#MyEditorExeName}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyEditorExeName}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\Applications\{#MyEditorExeName}\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#MyEditorExeName}"; Description: "{cm:LaunchProgram,{#MyEditorName}}"; Flags: nowait postinstall skipifsilent unchecked

[Code]
{ Stops background helper processes (fct-cli.exe office-host) that run from this
  installation's folder, so files can be replaced or removed. Other copies are untouched. }
procedure StopHelpersInAppDir();
var
  Locator, Service, Processes, Process: Variant;
  I: Integer;
  AppDir, ExePath: String;
begin
  AppDir := Lowercase(AddBackslash(ExpandConstant('{app}')));
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\CIMV2');
    Processes := Service.ExecQuery('SELECT ProcessId, ExecutablePath FROM Win32_Process WHERE Name = ''fct-cli.exe''');
    for I := 0 to Processes.Count - 1 do
    begin
      Process := Processes.ItemIndex(I);
      if not VarIsNull(Process.ExecutablePath) then
      begin
        ExePath := Process.ExecutablePath;
        if Pos(AppDir, Lowercase(ExePath)) = 1 then
          Process.Terminate();
      end;
    end;
  except
    { WMI unavailable: nothing to do }
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    StopHelpersInAppDir();
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopHelpersInAppDir();
end;
