@echo off
REM ============================================================
REM ControlHVAC - CMMS de Climatización
REM Script de ejecución para Windows con verificación de Python y venv
REM ============================================================

setlocal enabledelayedexpansion
chcp 65001 >nul 2>&1

set "SCRIPT_DIR=%~dp0"
if "%SCRIPT_DIR:~-1%"=="\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"
set "VENV_DIR=%SCRIPT_DIR%\venv"
set "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"
set "REQUIREMENTS=%SCRIPT_DIR%\requirements.txt"
set "SETUP_HELPER=%SCRIPT_DIR%\packaging\windows\setup_python_env.ps1"

echo ============================================
echo   ControlHVAC - CMMS de Climatizacion
echo ============================================
echo.

REM --- 1. Fast check: if venv already exists and has all required packages, launch right away ---
if exist "%VENV_PYTHON%" (
    "%VENV_PYTHON%" -c "import PySide6, PIL, openpyxl, fpdf" >nul 2>&1
    if !errorlevel! equ 0 (
        echo [OK] Entorno virtual y dependencias verificados
        goto :launch_app
    )
)

REM --- 2. Run PowerShell verifier/installer (detects real Python, offers auto-download, creates venv & installs deps) ---
if exist "%SETUP_HELPER%" (
    echo [INFO] Verificando Python, dependencias y entorno virtual ^(venv^)...
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SETUP_HELPER%" -AppDir "%SCRIPT_DIR%"
    if !errorlevel! neq 0 (
        echo [ERROR] No se pudo completar la configuracion del entorno virtual.
        pause
        exit /b 1
    )
    if exist "%VENV_PYTHON%" goto :launch_app
)

REM --- 3. Fallback inline check if setup helper is not present ---
set "PYTHON_CMD="
py -3 -c "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
if !errorlevel! equ 0 set "PYTHON_CMD=py -3"

if not defined PYTHON_CMD (
    python -c "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
    if !errorlevel! equ 0 set "PYTHON_CMD=python"
)

if not defined PYTHON_CMD (
    echo [ERROR] Python 3.10+ no encontrado.
    echo         Descargue Python desde: https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist "%VENV_PYTHON%" (
    echo [INFO] Creando entorno virtual en %VENV_DIR%...
    %PYTHON_CMD% -m venv "%VENV_DIR%"
    if !errorlevel! neq 0 (
        echo [ERROR] No se pudo crear el entorno virtual.
        pause
        exit /b 1
    )
)

"%VENV_PYTHON%" -m pip --version >nul 2>&1
if !errorlevel! neq 0 (
    "%VENV_PYTHON%" -m ensurepip --upgrade >nul 2>&1
)

"%VENV_PYTHON%" -c "import PySide6, PIL, openpyxl, fpdf" >nul 2>&1
if !errorlevel! neq 0 (
    echo [INFO] Instalando dependencias desde requirements.txt...
    "%VENV_PYTHON%" -m pip install --upgrade pip --quiet
    "%VENV_PYTHON%" -m pip install -r "%REQUIREMENTS%"
    if !errorlevel! neq 0 (
        echo [ERROR] Error al instalar dependencias en venv.
        pause
        exit /b 1
    )
)

:launch_app
echo.
echo [INFO] Iniciando ControlHVAC desde entorno virtual ^(venv^)...
echo ============================================
echo.

cd /d "%SCRIPT_DIR%"
"%VENV_PYTHON%" -m src.main %*
set "EXIT_CODE=%errorlevel%"

if %EXIT_CODE% neq 0 (
    echo.
    echo [WARN] La aplicacion termino con codigo de error: %EXIT_CODE%
    pause
)

exit /b %EXIT_CODE%
