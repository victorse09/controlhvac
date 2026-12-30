Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

[System.Windows.Forms.Application]::EnableVisualStyles()

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$appVersion = "1.1.2"
$cfgFile = Join-Path $scriptDir "src\app\config.py"
if (Test-Path $cfgFile) {
    $m = [regex]::Match((Get-Content $cfgFile -Raw), 'APP_VERSION\s*=\s*"([^"]+)"')
    if ($m.Success) { $appVersion = $m.Groups[1].Value }
}

$form = New-Object System.Windows.Forms.Form
$form.Text = "Instalador de ControlHVAC v$appVersion"
$form.Size = New-Object System.Drawing.Size(580, 470)
$form.StartPosition = "CenterScreen"
$form.FormBorderStyle = "FixedDialog"
$form.MaximizeBox = $false
$form.MinimizeBox = $true
$form.BackColor = [System.Drawing.Color]::FromArgb(248, 250, 252)

# Title Panel
$topPanel = New-Object System.Windows.Forms.Panel
$topPanel.Size = New-Object System.Drawing.Size(580, 82)
$topPanel.BackColor = [System.Drawing.Color]::FromArgb(15, 23, 42)
$form.Controls.Add($topPanel)

$titleLabel = New-Object System.Windows.Forms.Label
$titleLabel.Text = "ControlHVAC - CMMS Climatización"
$titleLabel.Font = New-Object System.Drawing.Font("Segoe UI", 14, [System.Drawing.FontStyle]::Bold)
$titleLabel.ForeColor = [System.Drawing.Color]::FromArgb(56, 189, 248)
$titleLabel.Location = New-Object System.Drawing.Point(20, 14)
$titleLabel.Size = New-Object System.Drawing.Size(520, 30)
$topPanel.Controls.Add($titleLabel)

$subTitle = New-Object System.Windows.Forms.Label
$subTitle.Text = "Asistente de Instalación para Windows (v$appVersion) — Con verificación de Python y venv"
$subTitle.Font = New-Object System.Drawing.Font("Segoe UI", 9)
$subTitle.ForeColor = [System.Drawing.Color]::FromArgb(203, 213, 225)
$subTitle.Location = New-Object System.Drawing.Point(22, 46)
$subTitle.Size = New-Object System.Drawing.Size(530, 20)
$topPanel.Controls.Add($subTitle)

# Directory label
$dirLabel = New-Object System.Windows.Forms.Label
$dirLabel.Text = "Carpeta de instalación de la aplicación:"
$dirLabel.Font = New-Object System.Drawing.Font("Segoe UI", 9, [System.Drawing.FontStyle]::Bold)
$dirLabel.ForeColor = [System.Drawing.Color]::FromArgb(30, 41, 59)
$dirLabel.Location = New-Object System.Drawing.Point(25, 102)
$dirLabel.Size = New-Object System.Drawing.Size(500, 20)
$form.Controls.Add($dirLabel)

$pathBox = New-Object System.Windows.Forms.TextBox
$pathBox.Text = "$env:LOCALAPPDATA\Programs\ControlHVAC"
$pathBox.Font = New-Object System.Drawing.Font("Segoe UI", 9)
$pathBox.Location = New-Object System.Drawing.Point(25, 126)
$pathBox.Size = New-Object System.Drawing.Size(400, 26)
$form.Controls.Add($pathBox)

$browseBtn = New-Object System.Windows.Forms.Button
$browseBtn.Text = "Examinar..."
$browseBtn.Font = New-Object System.Drawing.Font("Segoe UI", 9)
$browseBtn.Location = New-Object System.Drawing.Point(435, 124)
$browseBtn.Size = New-Object System.Drawing.Size(105, 30)
$browseBtn.Add_Click({
    $fbd = New-Object System.Windows.Forms.FolderBrowserDialog
    $fbd.SelectedPath = $pathBox.Text
    if ($fbd.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
        $pathBox.Text = $fbd.SelectedPath
    }
})
$form.Controls.Add($browseBtn)

# Options checkboxes
$chkSetupVenv = New-Object System.Windows.Forms.CheckBox
$chkSetupVenv.Text = "Verificar Python 3.10+, descargar/instalar dependencias faltantes y crear venv"
$chkSetupVenv.Checked = $true
$chkSetupVenv.Font = New-Object System.Drawing.Font("Segoe UI", 9, [System.Drawing.FontStyle]::Bold)
$chkSetupVenv.ForeColor = [System.Drawing.Color]::FromArgb(15, 23, 42)
$chkSetupVenv.Location = New-Object System.Drawing.Point(25, 170)
$chkSetupVenv.Size = New-Object System.Drawing.Size(520, 24)
$form.Controls.Add($chkSetupVenv)

$chkDesktop = New-Object System.Windows.Forms.CheckBox
$chkDesktop.Text = "Crear acceso directo en el Escritorio"
$chkDesktop.Checked = $true
$chkDesktop.Font = New-Object System.Drawing.Font("Segoe UI", 9)
$chkDesktop.ForeColor = [System.Drawing.Color]::FromArgb(51, 65, 85)
$chkDesktop.Location = New-Object System.Drawing.Point(25, 202)
$chkDesktop.Size = New-Object System.Drawing.Size(450, 24)
$form.Controls.Add($chkDesktop)

$chkStart = New-Object System.Windows.Forms.CheckBox
$chkStart.Text = "Crear acceso en el Menú Inicio"
$chkStart.Checked = $true
$chkStart.Font = New-Object System.Drawing.Font("Segoe UI", 9)
$chkStart.ForeColor = [System.Drawing.Color]::FromArgb(51, 65, 85)
$chkStart.Location = New-Object System.Drawing.Point(25, 232)
$chkStart.Size = New-Object System.Drawing.Size(450, 24)
$form.Controls.Add($chkStart)

$chkLaunch = New-Object System.Windows.Forms.CheckBox
$chkLaunch.Text = "Ejecutar ControlHVAC al finalizar la instalación"
$chkLaunch.Checked = $true
$chkLaunch.Font = New-Object System.Drawing.Font("Segoe UI", 9)
$chkLaunch.ForeColor = [System.Drawing.Color]::FromArgb(51, 65, 85)
$chkLaunch.Location = New-Object System.Drawing.Point(25, 262)
$chkLaunch.Size = New-Object System.Drawing.Size(450, 24)
$form.Controls.Add($chkLaunch)

# Progress Bar & Status
$progressBar = New-Object System.Windows.Forms.ProgressBar
$progressBar.Location = New-Object System.Drawing.Point(25, 305)
$progressBar.Size = New-Object System.Drawing.Size(515, 20)
$progressBar.Visible = $false
$form.Controls.Add($progressBar)

$statusLabel = New-Object System.Windows.Forms.Label
$statusLabel.Text = ""
$statusLabel.Font = New-Object System.Drawing.Font("Segoe UI", 8.5)
$statusLabel.ForeColor = [System.Drawing.Color]::FromArgb(100, 116, 139)
$statusLabel.Location = New-Object System.Drawing.Point(25, 330)
$statusLabel.Size = New-Object System.Drawing.Size(515, 36)
$form.Controls.Add($statusLabel)

# Action Buttons
$installBtn = New-Object System.Windows.Forms.Button
$installBtn.Text = "Instalar Ahora"
$installBtn.Font = New-Object System.Drawing.Font("Segoe UI", 9.5, [System.Drawing.FontStyle]::Bold)
$installBtn.BackColor = [System.Drawing.Color]::FromArgb(14, 165, 233)
$installBtn.ForeColor = [System.Drawing.Color]::White
$installBtn.FlatStyle = [System.Windows.Forms.FlatStyle]::Flat
$installBtn.Location = New-Object System.Drawing.Point(285, 378)
$installBtn.Size = New-Object System.Drawing.Size(140, 34)

$cancelBtn = New-Object System.Windows.Forms.Button
$cancelBtn.Text = "Cancelar"
$cancelBtn.Font = New-Object System.Drawing.Font("Segoe UI", 9)
$cancelBtn.Location = New-Object System.Drawing.Point(435, 378)
$cancelBtn.Size = New-Object System.Drawing.Size(105, 34)
$cancelBtn.Add_Click({ $form.Close() })

$form.Controls.Add($installBtn)
$form.Controls.Add($cancelBtn)

# Installation Logic
$installBtn.Add_Click({
    $targetPath = $pathBox.Text.Trim()
    if ([string]::IsNullOrWhiteSpace($targetPath)) {
        [System.Windows.Forms.MessageBox]::Show("Por favor especifica una ruta válida.", "Error", "OK", "Warning")
        return
    }

    $installBtn.Enabled = $false
    $browseBtn.Enabled = $false
    $pathBox.Enabled = $false
    $cancelBtn.Enabled = $false
    $progressBar.Visible = $true
    $progressBar.Style = "Marquee"
    $statusLabel.ForeColor = [System.Drawing.Color]::FromArgb(100, 116, 139)
    $statusLabel.Text = "Copiando archivos de ControlHVAC..."
    $form.Refresh()

    try {
        if (-not (Test-Path $targetPath)) {
            New-Item -ItemType Directory -Path $targetPath -Force | Out-Null
        }

        # Copy compiled dist\ControlHVAC if available
        $compiledDir = Join-Path $scriptDir "dist\ControlHVAC"
        if (-not (Test-Path $compiledDir)) {
            $compiledDir = Join-Path $scriptDir "ControlHVAC"
        }
        $hasCompiledExe = $false
        if (Test-Path (Join-Path $compiledDir "ControlHVAC.exe")) {
            Copy-Item -Path "$compiledDir\*" -Destination $targetPath -Recurse -Force
            $hasCompiledExe = $true
        }

        # Always copy source, assets, requirements.txt, run.bat and setup_python_env.ps1 for venv mode
        foreach ($folder in @("src", "assets")) {
            $srcFolder = Join-Path $scriptDir $folder
            if (Test-Path $srcFolder) {
                Copy-Item -Path $srcFolder -Destination $targetPath -Recurse -Force
            }
        }
        foreach ($file in @("requirements.txt", "run.bat")) {
            $srcFile = Join-Path $scriptDir $file
            if (Test-Path $srcFile) {
                Copy-Item -Path $srcFile -Destination $targetPath -Force
            }
        }
        $setupHelperSrc = Join-Path $scriptDir "packaging\windows\setup_python_env.ps1"
        if (Test-Path $setupHelperSrc) {
            $helperDstDir = Join-Path $targetPath "packaging\windows"
            New-Item -ItemType Directory -Path $helperDstDir -Force | Out-Null
            Copy-Item -Path $setupHelperSrc -Destination $helperDstDir -Force
        }

        # Step 2: Verify Python, dependencies, and setup venv
        if ($chkSetupVenv.Checked) {
            $statusLabel.Text = "Verificando Python 3.10+, dependencias y creando entorno virtual (venv)..."
            $form.Refresh()
            $helperScript = Join-Path $targetPath "packaging\windows\setup_python_env.ps1"
            if (Test-Path $helperScript) {
                $proc = Start-Process -FilePath "powershell.exe" `
                    -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$helperScript`" -AppDir `"$targetPath`" -Interactive" `
                    -Wait -PassThru
                if ($proc.ExitCode -ne 0 -and -not $hasCompiledExe) {
                    throw "La configuración del entorno Python / venv no pudo completarse (código $($proc.ExitCode))."
                }
            }
        }

        $statusLabel.Text = "Configurando accesos directos..."
        $form.Refresh()

        $wshShell = New-Object -ComObject WScript.Shell
        $exeTarget = Join-Path $targetPath "ControlHVAC.exe"
        $batTarget = Join-Path $targetPath "run.bat"
        $launchTarget = if (Test-Path $exeTarget) { $exeTarget } else { $batTarget }
        $iconCandidates = @(
            (Join-Path $targetPath "app_icon.ico"),
            (Join-Path $targetPath "assets\icons\app_icon.ico"),
            (Join-Path $targetPath "_internal\assets\icons\app_icon.ico")
        )
        $iconTarget = ($iconCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1)
        $exeIconLoc = if (Test-Path $exeTarget) { "$exeTarget,0" } elseif ($iconTarget) { "$iconTarget,0" } else { $null }
        $batIconLoc = if ($iconTarget) { "$iconTarget,0" } else { $exeIconLoc }

        if ($chkDesktop.Checked) {
            $desktopDir = [Environment]::GetFolderPath("Desktop")
            $dShortcut = $wshShell.CreateShortcut((Join-Path $desktopDir "ControlHVAC.lnk"))
            $dShortcut.TargetPath = $launchTarget
            $dShortcut.WorkingDirectory = $targetPath
            if ($exeIconLoc) { $dShortcut.IconLocation = $exeIconLoc }
            $dShortcut.Description = "ControlHVAC CMMS"
            $dShortcut.Save()
        }

        if ($chkStart.Checked) {
            $startDir = [Environment]::GetFolderPath("Programs")
            $appMenu = Join-Path $startDir "ControlHVAC"
            if (-not (Test-Path $appMenu)) { New-Item -ItemType Directory -Path $appMenu -Force | Out-Null }
            $sShortcut = $wshShell.CreateShortcut((Join-Path $appMenu "ControlHVAC.lnk"))
            $sShortcut.TargetPath = $launchTarget
            $sShortcut.WorkingDirectory = $targetPath
            if ($exeIconLoc) { $sShortcut.IconLocation = $exeIconLoc }
            $sShortcut.Description = "ControlHVAC CMMS"
            $sShortcut.Save()

            if (Test-Path $batTarget) {
                $vShortcut = $wshShell.CreateShortcut((Join-Path $appMenu "ControlHVAC (Entorno Virtual Python).lnk"))
                $vShortcut.TargetPath = $batTarget
                $vShortcut.WorkingDirectory = $targetPath
                if ($batIconLoc) { $vShortcut.IconLocation = $batIconLoc }
                $vShortcut.Description = "ControlHVAC CMMS (Ejecutar con venv)"
                $vShortcut.Save()
            }
        }

        $progressBar.Style = "Continuous"
        $progressBar.Value = 100
        $statusLabel.Text = "¡Instalación finalizada con éxito!"
        $statusLabel.ForeColor = [System.Drawing.Color]::FromArgb(22, 163, 74)

        if ($chkLaunch.Checked -and (Test-Path $launchTarget)) {
            Start-Process -FilePath $launchTarget -WorkingDirectory $targetPath
        }

        [System.Windows.Forms.MessageBox]::Show("¡ControlHVAC se instaló correctamente!", "Instalación Exitosa", "OK", "Information")
        $form.Close()
    }
    catch {
        $progressBar.Visible = $false
        $statusLabel.Text = "Error en la instalación: $($_.Exception.Message)"
        $statusLabel.ForeColor = [System.Drawing.Color]::FromArgb(220, 38, 38)
        [System.Windows.Forms.MessageBox]::Show("Ocurrió un error durante la instalación:`n$($_.Exception.Message)", "Error de Instalación", "OK", "Error")
        $installBtn.Enabled = $true
        $browseBtn.Enabled = $true
        $pathBox.Enabled = $true
        $cancelBtn.Enabled = $true
    }
})

[void]$form.ShowDialog()
