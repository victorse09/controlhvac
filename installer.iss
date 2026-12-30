#ifndef MyAppVersion
  #define MyAppVersion "1.1.2"
#endif

[Setup]
AppId={{D37B75A1-9456-42C4-8551-A59B0B7C6DE4}
AppName=ControlHVAC
AppVersion={#MyAppVersion}
AppPublisher=HVAC Systems
AppPublisherURL=https://github.com/victorse09/controlhvac
AppSupportURL=https://github.com/victorse09/controlhvac/issues
AppUpdatesURL=https://github.com/victorse09/controlhvac/releases
DefaultDirName={autopf}\ControlHVAC
DefaultGroupName=ControlHVAC
DisableProgramGroupPage=yes
OutputDir=installer_output
OutputBaseFilename=ControlHVAC_Setup_v{#MyAppVersion}
SetupIconFile=assets\icons\app_icon.ico
UninstallDisplayIcon={app}\ControlHVAC.exe
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce
Name: "setupvenv"; Description: "Verificar Python 3.10+, descargar/instalar dependencias faltantes y configurar entorno virtual (venv)"; GroupDescription: "Entorno Python y Dependencias:"; Flags: checkedonce

[Files]
; Aplicación compilada (ejecutable principal + bibliotecas Qt6/Python embebidas)
Source: "dist\ControlHVAC\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Ícono de aplicación en raíz y recursos/código fuente para entorno virtual (venv)
Source: "assets\icons\app_icon.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "assets\*"; DestDir: "{app}\assets"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "src\*"; DestDir: "{app}\src"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__,*.pyc,*.pyo"
Source: "requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "run.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "packaging\windows\setup_python_env.ps1"; DestDir: "{app}\packaging\windows"; Flags: ignoreversion

[Icons]
Name: "{group}\ControlHVAC"; Filename: "{app}\ControlHVAC.exe"; WorkingDir: "{app}"; IconFilename: "{app}\ControlHVAC.exe"; IconIndex: 0
Name: "{group}\ControlHVAC (Entorno Virtual Python)"; Filename: "{app}\run.bat"; WorkingDir: "{app}"; IconFilename: "{app}\app_icon.ico"; IconIndex: 0
Name: "{group}\Verificar Dependencias Python y venv"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\packaging\windows\setup_python_env.ps1"" -AppDir ""{app}"" -Interactive"; WorkingDir: "{app}"; IconFilename: "{app}\app_icon.ico"; IconIndex: 0
Name: "{group}\{cm:UninstallProgram,ControlHVAC}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ControlHVAC"; Filename: "{app}\ControlHVAC.exe"; WorkingDir: "{app}"; IconFilename: "{app}\ControlHVAC.exe"; IconIndex: 0; Tasks: desktopicon

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\packaging\windows\setup_python_env.ps1"" -AppDir ""{app}"" -Interactive"; WorkingDir: "{app}"; StatusMsg: "Verificando Python, dependencias y creando entorno virtual (venv)..."; Flags: waituntilterminated; Tasks: setupvenv
Filename: "{app}\ControlHVAC.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,ControlHVAC}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\venv"
Type: filesandordirs; Name: "{app}\src\__pycache__"
