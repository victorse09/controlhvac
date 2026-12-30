<#
.SYNOPSIS
    Verificador e instalador de Python, dependencias y entorno virtual (venv) para ControlHVAC en Windows.
.DESCRIPTION
    1. Verifica que exista Python 3.10+ real (ignorando el stub de Microsoft Store en WindowsApps).
    2. Si falta Python, ofrece al usuario la opción de descargarlo e instalarlo automáticamente
       (mediante winget o descargando el instalador oficial desde python.org).
    3. Verifica Microsoft Visual C++ Redistributable (requerido por Qt6/PySide6) y ofrece instalarlo si falta.
    4. Crea o repara el entorno virtual (venv) en <AppDir>\venv, inicializa pip (ensurepip) y verifica
       las dependencias de Python (PySide6, Pillow, openpyxl, fpdf2).
    5. Si faltan dependencias en venv, ofrece descargarlas e instalarlas automáticamente desde requirements.txt.
#>
param(
    [string]$AppDir = "",
    [string]$RequirementsFile = "",
    [switch]$Interactive,
    [switch]$AutoInstall
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

if ([string]::IsNullOrWhiteSpace($AppDir)) {
    $scriptParent = Split-Path -Parent $MyInvocation.MyCommand.Definition
    if (Test-Path (Join-Path $scriptParent "requirements.txt")) {
        $AppDir = $scriptParent
    } else {
        $candidate = Split-Path -Parent (Split-Path -Parent $scriptParent)
        if (Test-Path (Join-Path $candidate "requirements.txt")) {
            $AppDir = $candidate
        } else {
            $AppDir = $scriptParent
        }
    }
}

if ([string]::IsNullOrWhiteSpace($RequirementsFile)) {
    $RequirementsFile = Join-Path $AppDir "requirements.txt"
}

$VenvDir = Join-Path $AppDir "venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$LogFile = Join-Path $env:TEMP "ControlHVAC_setup_env.log"

if ($Interactive) {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
}

function Write-Log {
    param([string]$Message, [string]$Color = "Gray")
    $ts = Get-Date -Format "HH:mm:ss"
    $line = "[$ts] $Message"
    try { Add-Content -Path $LogFile -Value $line -Encoding UTF8 } catch {}
    Write-Host $line -ForegroundColor $Color
}

function Ask-UserYesNo {
    param([string]$Title, [string]$Message)
    if ($AutoInstall) { return $true }
    if ($Interactive) {
        $res = [System.Windows.Forms.MessageBox]::Show(
            $Message,
            $Title,
            [System.Windows.Forms.MessageBoxButtons]::YesNo,
            [System.Windows.Forms.MessageBoxIcon]::Question
        )
        return ($res -eq [System.Windows.Forms.DialogResult]::Yes)
    } else {
        Write-Host ""
        Write-Host $Message -ForegroundColor Yellow
        $ans = Read-Host "¿Desea continuar? (S/N)"
        return ($ans -match '^(s|si|sí|y|yes)$')
    }
}

function Show-UserInfo {
    param([string]$Title, [string]$Message, [string]$Icon = "Information")
    Write-Log "$Title - $Message" "Cyan"
    if ($Interactive) {
        $mbIcon = [System.Windows.Forms.MessageBoxIcon]::Information
        if ($Icon -eq "Warning") { $mbIcon = [System.Windows.Forms.MessageBoxIcon]::Warning }
        elseif ($Icon -eq "Error") { $mbIcon = [System.Windows.Forms.MessageBoxIcon]::Error }
        [System.Windows.Forms.MessageBox]::Show(
            $Message,
            $Title,
            [System.Windows.Forms.MessageBoxButtons]::OK,
            $mbIcon
        ) | Out-Null
    }
}

function Refresh-SessionPath {
    $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$userPath;$machinePath"
}

function Test-ValidPythonExe {
    param([string]$ExePath)
    if ([string]::IsNullOrWhiteSpace($ExePath)) { return $null }
    if (-not (Test-Path $ExePath)) { return $null }
    # Ignore Microsoft Store fake alias stubs in WindowsApps
    if ($ExePath -like "*\Microsoft\WindowsApps\*") { return $null }
    try {
        $verOut = & $ExePath -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')" 2>$null
        if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($verOut)) { return $null }
        $verText = ($verOut | Select-Object -First 1).Trim()
        $parts = $verText.Split(".")
        $major = [int]$parts[0]
        $minor = [int]$parts[1]
        if ($major -gt 3 -or ($major -eq 3 -and $minor -ge 10)) {
            return [PSCustomObject]@{
                Exe = $ExePath
                Version = $verText
                Major = $major
                Minor = $minor
            }
        }
    } catch {
        return $null
    }
    return $null
}

function Find-Python310Plus {
    $candidates = New-Object System.Collections.Generic.List[string]

    # 1. Try Windows py launcher first
    $pyLauncher = Get-Command "py.exe" -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        try {
            $detected = & $pyLauncher.Source -3 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($detected)) {
                $candidates.Add(($detected | Select-Object -First 1).Trim())
            }
        } catch {}
    }

    # 2. Try python / python3 on PATH
    foreach ($cmdName in @("python.exe", "python3.exe")) {
        $cmds = Get-Command $cmdName -All -ErrorAction SilentlyContinue
        foreach ($c in $cmds) {
            if ($c.Source) { $candidates.Add($c.Source) }
        }
    }

    # 3. Search standard Windows Python installation directories (newest first)
    $searchRoots = @(
        "$env:LOCALAPPDATA\Programs\Python",
        "$env:ProgramFiles",
        "C:\"
    )
    foreach ($root in $searchRoots) {
        if (Test-Path $root) {
            $pyDirs = Get-ChildItem -Path $root -Directory -Filter "Python3*" -ErrorAction SilentlyContinue | Sort-Object Name -Descending
            foreach ($d in $pyDirs) {
                $exe = Join-Path $d.FullName "python.exe"
                if (Test-Path $exe) { $candidates.Add($exe) }
            }
        }
    }

    $seen = @{}
    foreach ($cand in $candidates) {
        $norm = $cand.ToLowerInvariant()
        if ($seen.ContainsKey($norm)) { continue }
        $seen[$norm] = $true
        $info = Test-ValidPythonExe -ExePath $cand
        if ($null -ne $info) {
            return $info
        }
    }
    return $null
}

function Install-PythonAutomatic {
    Write-Log "Iniciando descarga e instalación automática de Python 3.12..." "Yellow"

    # Method 1: Try winget if available
    $winget = Get-Command "winget.exe" -ErrorAction SilentlyContinue
    if ($winget) {
        try {
            Write-Log "Intentando instalar Python 3.12 mediante winget..." "Cyan"
            $p = Start-Process -FilePath $winget.Source `
                -ArgumentList "install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements" `
                -Wait -PassThru -NoNewWindow
            if ($p.ExitCode -eq 0) {
                Refresh-SessionPath
                $found = Find-Python310Plus
                if ($null -ne $found) { return $found }
            }
        } catch {
            Write-Log "winget no pudo completar la instalación: $($_.Exception.Message)" "Yellow"
        }
    }

    # Method 2: Direct download from python.org
    $pyUrl = "https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe"
    $installerPath = Join-Path $env:TEMP "python-3.12.8-amd64.exe"
    Write-Log "Descargando instalador oficial de Python 3.12.8 desde python.org..." "Cyan"
    try {
        Invoke-WebRequest -Uri $pyUrl -OutFile $installerPath -UseBasicParsing
    } catch {
        throw "No se pudo descargar Python desde python.org. Verifique su conexión a Internet. Detalle: $($_.Exception.Message)"
    }

    Write-Log "Instalando Python 3.12.8 (usuario actual, agregando al PATH y pip)..." "Cyan"
    $proc = Start-Process -FilePath $installerPath `
        -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_pip=1 Include_test=0 SimpleInstall=1" `
        -Wait -PassThru
    try { Remove-Item -Path $installerPath -Force -ErrorAction SilentlyContinue } catch {}

    if ($proc.ExitCode -ne 0) {
        throw "El instalador de Python finalizó con código de error $($proc.ExitCode)."
    }

    Refresh-SessionPath
    $found = Find-Python310Plus
    if ($null -eq $found) {
        throw "Python se instaló pero no se pudo localizar python.exe. Reinicie el instalador o abra una nueva terminal."
    }
    return $found
}

function Ensure-VCRedist {
    $sys32 = [Environment]::GetFolderPath("System")
    $vc1 = Join-Path $sys32 "vcruntime140.dll"
    $vc2 = Join-Path $sys32 "vcruntime140_1.dll"
    $msvcp = Join-Path $sys32 "msvcp140.dll"
    if ((Test-Path $vc1) -and (Test-Path $vc2) -and (Test-Path $msvcp)) {
        Write-Log "[OK] Bibliotecas Microsoft Visual C++ Runtime detectadas." "Green"
        return
    }

    $wantVC = Ask-UserYesNo -Title "Dependencia de Windows Faltante (Visual C++)" -Message (
        "No se detectaron las bibliotecas Microsoft Visual C++ 2015-2022 Redistributable (requeridas por PySide6 / Qt6 en Windows).`n`n" +
        "¿Desea descargar e instalar automáticamente Microsoft Visual C++ Redistributable (x64) ahora?"
    )
    if (-not $wantVC) {
        Write-Log "[AVISO] Usuario omitió la instalación de Visual C++ Redistributable." "Yellow"
        return
    }

    $vcUrl = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
    $vcExe = Join-Path $env:TEMP "vc_redist.x64.exe"
    try {
        Write-Log "Descargando Microsoft Visual C++ Redistributable (x64)..." "Cyan"
        Invoke-WebRequest -Uri $vcUrl -OutFile $vcExe -UseBasicParsing
        Write-Log "Instalando Microsoft Visual C++ Redistributable..." "Cyan"
        Start-Process -FilePath $vcExe -ArgumentList "/install /passive /norestart" -Wait
        Remove-Item -Path $vcExe -Force -ErrorAction SilentlyContinue
        Write-Log "[OK] Visual C++ Redistributable instalado." "Green"
    } catch {
        Write-Log "[AVISO] No se pudo instalar Visual C++ Redistributable: $($_.Exception.Message)" "Yellow"
    }
}

function Get-MissingPythonModules {
    param([string]$PythonExe)
    $checkCode = @"
import importlib
required = [('PySide6', 'PySide6-Essentials'), ('PIL', 'Pillow'), ('openpyxl', 'openpyxl'), ('fpdf', 'fpdf2')]
missing = []
for mod, pkg in required:
    try:
        importlib.import_module(mod)
    except Exception:
        missing.append(pkg)
print(','.join(missing))
"@
    try {
        $out = & $PythonExe -c $checkCode 2>$null
        if ($LASTEXITCODE -ne 0) {
            return @("PySide6-Essentials", "Pillow", "openpyxl", "fpdf2")
        }
        $line = ($out | Select-Object -First 1)
        if ([string]::IsNullOrWhiteSpace($line)) {
            return @()
        }
        return ($line.Trim().Split(",") | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    } catch {
        return @("PySide6-Essentials", "Pillow", "openpyxl", "fpdf2")
    }
}

# ==============================================================================
# MAIN FLOW
# ==============================================================================
try {
    Write-Log "============================================================" "Cyan"
    Write-Log "ControlHVAC - Verificación de Python, Dependencias y venv" "Cyan"
    Write-Log "Carpeta de aplicación: $AppDir" "Gray"
    Write-Log "============================================================" "Cyan"

    # 1. Verify Visual C++ runtime (required by PySide6 / Qt6)
    Ensure-VCRedist

    # 2. Verify Python 3.10+
    $pyInfo = Find-Python310Plus
    if ($null -eq $pyInfo) {
        Write-Log "[AVISO] No se encontró Python 3.10 o superior en el equipo." "Yellow"
        $installPy = Ask-UserYesNo -Title "Python 3.10+ no detectado" -Message (
            "ControlHVAC requiere Python 3.10 o superior para configurar su entorno virtual (venv) y dependencias.`n`n" +
            "¿Desea descargar e instalar Python 3.12 automáticamente ahora?"
        )
        if ($installPy) {
            $pyInfo = Install-PythonAutomatic
            Write-Log "[OK] Python $($pyInfo.Version) instalado en: $($pyInfo.Exe)" "Green"
        } else {
            Show-UserInfo -Title "Instalación de Python Omitida" -Icon "Warning" -Message (
                "Se omitió la descarga de Python. Puede ejecutar ControlHVAC usando el ejecutable compilado (ControlHVAC.exe), " +
                "o instalar Python 3.10+ más adelante desde https://www.python.org/downloads/ y ejecutar run.bat."
            )
            exit 0
        }
    } else {
        Write-Log "[OK] Python $($pyInfo.Version) detectado en: $($pyInfo.Exe)" "Green"
    }

    # 3. Verify or Create Virtual Environment (venv)
    $venvOk = $false
    if (Test-Path $VenvPython) {
        try {
            $vTest = & $VenvPython -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($vTest)) {
                $venvOk = $true
                Write-Log "[OK] Entorno virtual existente y operativo (Python $($vTest.Trim())): $VenvDir" "Green"
            }
        } catch {
            $venvOk = $false
        }
    }

    if (-not $venvOk) {
        if (Test-Path $VenvDir) {
            Write-Log "[INFO] Reparando entorno virtual dañado o desactualizado en $VenvDir..." "Yellow"
            Remove-Item -Path $VenvDir -Recurse -Force -ErrorAction SilentlyContinue
        }
        Write-Log "[INFO] Creando entorno virtual (venv) en $VenvDir..." "Yellow"
        & $pyInfo.Exe -m venv $VenvDir
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) {
            throw "No se pudo crear el entorno virtual en '$VenvDir'."
        }
        Write-Log "[OK] Entorno virtual creado correctamente." "Green"
    }

    # Ensure pip exists inside venv
    & $VenvPython -m pip --version 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Log "[INFO] Inicializando pip dentro del entorno virtual (ensurepip)..." "Yellow"
        & $VenvPython -m ensurepip --upgrade
    }

    # 4. Verify required Python dependencies inside venv
    $missing = Get-MissingPythonModules -PythonExe $VenvPython
    if ($missing.Count -eq 0) {
        Write-Log "[OK] Todas las dependencias de Python están instaladas en venv." "Green"
        exit 0
    }

    $missingList = $missing -join ", "
    Write-Log "[AVISO] Dependencias faltantes en el entorno virtual: $missingList" "Yellow"

    $installDeps = Ask-UserYesNo -Title "Dependencias de Python Faltantes" -Message (
        "Se detectaron dependencias de Python faltantes en el entorno virtual (venv):`n`n" +
        "  • $missingList`n`n" +
        "¿Desea descargar e instalar estas dependencias automáticamente ahora?"
    )

    if (-not $installDeps) {
        Show-UserInfo -Title "Dependencias Pendientes" -Icon "Warning" -Message (
            "No se instalaron las dependencias en el entorno virtual (venv). " +
            "Cuando ejecute run.bat con conexión a Internet se volverá a ofrecer su instalación."
        )
        exit 0
    }

    Write-Log "[INFO] Actualizando pip en el entorno virtual..." "Cyan"
    & $VenvPython -m pip install --upgrade pip --disable-pip-version-check 2>$null

    if (Test-Path $RequirementsFile) {
        Write-Log "[INFO] Descargando e instalando dependencias desde $RequirementsFile..." "Cyan"
        & $VenvPython -m pip install -r $RequirementsFile --disable-pip-version-check
    } else {
        Write-Log "[INFO] Descargando e instalando paquetes requeridos en venv..." "Cyan"
        & $VenvPython -m pip install "PySide6-Essentials>=6.7.0" "Pillow>=10.0.0" "openpyxl>=3.1.0" "fpdf2>=2.7.0" --disable-pip-version-check
    }

    if ($LASTEXITCODE -ne 0) {
        throw "Error al instalar dependencias de Python con pip. Verifique su conexión a Internet y revise el log en: $LogFile"
    }

    # Final verification
    $stillMissing = Get-MissingPythonModules -PythonExe $VenvPython
    if ($stillMissing.Count -gt 0) {
        throw "Algunas dependencias no pudieron verificarse tras la instalación: $($stillMissing -join ', ')"
    }

    Write-Log "[OK] Entorno virtual (venv) y todas las dependencias instalados y verificados." "Green"
    exit 0
}
catch {
    $errMsg = $_.Exception.Message
    Write-Log "[ERROR] $errMsg" "Red"
    Show-UserInfo -Title "Error al Configurar Dependencias Python" -Icon "Error" -Message (
        "Ocurrió un problema configurando el entorno Python / venv:`n`n$errMsg`n`n" +
        "Puede revisar el registro técnico en:`n$LogFile"
    )
    exit 1
}
