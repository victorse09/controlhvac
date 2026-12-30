param (
    [string]$InstallPath = "$env:LOCALAPPDATA\Programs\ControlHVAC",
    [switch]$SkipVenv
)

$ErrorActionPreference = "Stop"
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host "   Instalador de ControlHVAC para Windows    " -ForegroundColor Cyan
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host ""

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$CompiledDir = Join-Path $ScriptDir "ControlHVAC"
if (-not (Test-Path $CompiledDir)) {
    $CompiledDir = Join-Path $ScriptDir "dist\ControlHVAC"
}

Write-Host "[1/4] Copiando archivos a $InstallPath..." -ForegroundColor Yellow
if (-not (Test-Path $InstallPath)) {
    New-Item -ItemType Directory -Path $InstallPath -Force | Out-Null
}

$HasCompiledExe = $false
if (Test-Path (Join-Path $CompiledDir "ControlHVAC.exe")) {
    Copy-Item -Path "$CompiledDir\*" -Destination $InstallPath -Recurse -Force
    $HasCompiledExe = $true
}

foreach ($folder in @("src", "assets")) {
    $srcFolder = Join-Path $ScriptDir $folder
    if (Test-Path $srcFolder) {
        Copy-Item -Path $srcFolder -Destination $InstallPath -Recurse -Force
    }
}
foreach ($file in @("requirements.txt", "run.bat")) {
    $srcFile = Join-Path $ScriptDir $file
    if (Test-Path $srcFile) {
        Copy-Item -Path $srcFile -Destination $InstallPath -Force
    }
}
$setupHelperSrc = Join-Path $ScriptDir "packaging\windows\setup_python_env.ps1"
if (Test-Path $setupHelperSrc) {
    $helperDstDir = Join-Path $InstallPath "packaging\windows"
    New-Item -ItemType Directory -Path $helperDstDir -Force | Out-Null
    Copy-Item -Path $setupHelperSrc -Destination $helperDstDir -Force
}

if (-not $SkipVenv) {
    Write-Host "[2/4] Verificando Python, dependencias y entorno virtual (venv)..." -ForegroundColor Yellow
    $helperDst = Join-Path $InstallPath "packaging\windows\setup_python_env.ps1"
    if (Test-Path $helperDst) {
        & $helperDst -AppDir $InstallPath
    }
}

Write-Host "[3/4] Creando accesos directos..." -ForegroundColor Yellow
$WshShell = New-Object -ComObject WScript.Shell
$ExePath = Join-Path $InstallPath "ControlHVAC.exe"
$BatPath = Join-Path $InstallPath "run.bat"
$LaunchTarget = if (Test-Path $ExePath) { $ExePath } else { $BatPath }
$IconCandidates = @(
    (Join-Path $InstallPath "app_icon.ico"),
    (Join-Path $InstallPath "assets\icons\app_icon.ico"),
    (Join-Path $InstallPath "_internal\assets\icons\app_icon.ico")
)
$IconPath = ($IconCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1)
$ShortcutIconLoc = if (Test-Path $ExePath) { "$ExePath,0" } elseif ($IconPath) { "$IconPath,0" } else { $null }

# Desktop shortcut
$DesktopPath = [Environment]::GetFolderPath("Desktop")
$DesktopShortcut = $WshShell.CreateShortcut((Join-Path $DesktopPath "ControlHVAC.lnk"))
$DesktopShortcut.TargetPath = $LaunchTarget
$DesktopShortcut.WorkingDirectory = $InstallPath
if ($ShortcutIconLoc) { $DesktopShortcut.IconLocation = $ShortcutIconLoc }
$DesktopShortcut.Description = "ControlHVAC - Sistema CMMS de Climatización"
$DesktopShortcut.Save()

# Start Menu shortcut
$StartMenuPrograms = [Environment]::GetFolderPath("Programs")
$AppStartMenuDir = Join-Path $StartMenuPrograms "ControlHVAC"
if (-not (Test-Path $AppStartMenuDir)) {
    New-Item -ItemType Directory -Path $AppStartMenuDir -Force | Out-Null
}
$StartShortcut = $WshShell.CreateShortcut((Join-Path $AppStartMenuDir "ControlHVAC.lnk"))
$StartShortcut.TargetPath = $LaunchTarget
$StartShortcut.WorkingDirectory = $InstallPath
if ($ShortcutIconLoc) { $StartShortcut.IconLocation = $ShortcutIconLoc }
$StartShortcut.Description = "ControlHVAC - Sistema CMMS de Climatización"
$StartShortcut.Save()

Write-Host "[4/4] Instalación completada con éxito!" -ForegroundColor Green
Write-Host ""
Write-Host "Puedes abrir ControlHVAC desde tu Escritorio o el Menú Inicio." -ForegroundColor Cyan
Write-Host "Ruta instalada: $InstallPath" -ForegroundColor Gray
Write-Host ""
