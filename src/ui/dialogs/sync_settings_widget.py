"""
OwnCloud / WebDAV Synchronization Settings Tab Widget for ControlHVAC CMMS.
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.core.services.owncloud_sync_service import (
    OwnCloudError,
    OwnCloudSyncService,
    SyncConfig,
)
from src.ui.dialogs.bulk_equipment_widget import _create_section_card
from src.ui.icon_manager import IconManager


class OwnCloudSyncThread(QThread):
    """Background worker thread for ownCloud test, preview (plan), and sync operations."""

    progress = Signal(int, int, str)
    log_message = Signal(str)
    finished_result = Signal(str, dict)  # (action, result_dict)
    failed = Signal(str, str)  # (action, error_message)

    def __init__(
        self,
        sync_service: OwnCloudSyncService,
        action: str,
        data_dir: str,
        cfg: SyncConfig,
        mode: str = "bidirectional",
        create_folder_if_missing: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.sync_service = sync_service
        self.action = action  # "test" | "plan" | "sync"
        self.data_dir = data_dir
        self.cfg = cfg
        self.mode = mode
        self.create_folder_if_missing = create_folder_if_missing
        self._cancel_requested = False

    def request_cancel(self):
        self._cancel_requested = True

    def _is_cancelled(self) -> bool:
        return self._cancel_requested

    def run(self):
        try:
            if self.action == "test":
                self.log_message.emit(f"Probando conexión con {self.cfg.server_url}...")
                res = self.sync_service.test_connection(
                    cfg=self.cfg,
                    create_folder_if_missing=self.create_folder_if_missing,
                )
                self.finished_result.emit("test", res)

            elif self.action == "plan":
                plan = self.sync_service.plan_sync(
                    data_dir=self.data_dir,
                    mode=self.mode,
                    cfg=self.cfg,
                    log_cb=self.log_message.emit,
                )
                # Strip non-serializable client reference before crossing thread signal
                safe_plan = {
                    "mode": plan["mode"],
                    "uploads": plan["uploads"],
                    "downloads": plan["downloads"],
                    "delete_remote": plan["delete_remote"],
                    "delete_local": plan["delete_local"],
                    "conflicts": plan["conflicts"],
                    "unchanged": plan["unchanged"],
                    "remote_meta": plan["remote_meta"],
                }
                self.finished_result.emit("plan", safe_plan)

            elif self.action == "sync":
                res = self.sync_service.execute_sync(
                    data_dir=self.data_dir,
                    mode=self.mode,
                    cfg=self.cfg,
                    progress_cb=lambda cur, tot, msg: self.progress.emit(cur, tot, msg),
                    log_cb=self.log_message.emit,
                    cancel_check=self._is_cancelled,
                )
                self.finished_result.emit("sync", res)

        except OwnCloudError as e:
            self.failed.emit(self.action, str(e))
        except Exception as e:
            self.failed.emit(self.action, f"Error inesperado: {e}")


class SyncSettingsWidget(QWidget):
    """Settings tab widget to configure and run ownCloud WebDAV synchronization."""

    def __init__(self, main_window, parent=None):
        super().__init__(parent)
        self.main_window = main_window
        self.config = main_window.config
        self.sync_service: OwnCloudSyncService = (
            getattr(main_window, "owncloud_sync_service", None)
            or OwnCloudSyncService(self.config)
        )
        self.worker: Optional[OwnCloudSyncThread] = None

        self._setup_ui()
        self._load_config_into_ui()

    @property
    def is_busy(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def _setup_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        content = QWidget()
        content.setObjectName("scrollContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(14)

        # --- Top Status Banner ---
        status_banner = QFrame()
        status_banner.setObjectName("eqStatusBanner")
        sb_layout = QHBoxLayout(status_banner)
        sb_layout.setContentsMargins(14, 10, 14, 10)
        sb_layout.setSpacing(12)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(IconManager.get_pixmap("actions/refresh.svg", "#38BDF8", 22))
        icon_lbl.setStyleSheet("background: transparent; border: none;")
        sb_layout.addWidget(icon_lbl)

        status_col = QVBoxLayout()
        status_col.setContentsMargins(0, 0, 0, 0)
        status_col.setSpacing(2)
        self.lbl_status_title = QLabel("Sincronización ownCloud — Sin configurar")
        self.lbl_status_title.setStyleSheet("font-size: 13px; font-weight: 700; color: #38BDF8; background: transparent;")
        self.lbl_status_detail = QLabel("Configure la dirección IP/URL de su servidor ownCloud para compartir los mismos datos entre PC de escritorio y portátil.")
        self.lbl_status_detail.setObjectName("kvKeyLabel")
        self.lbl_status_detail.setWordWrap(True)
        self.lbl_status_detail.setStyleSheet("font-size: 11.5px; background: transparent;")
        status_col.addWidget(self.lbl_status_title)
        status_col.addWidget(self.lbl_status_detail)
        sb_layout.addLayout(status_col, 1)

        layout.addWidget(status_banner)

        # --- Card 1: Servidor ownCloud (WebDAV) ---
        card_conn, body_conn = _create_section_card("1. Conexión con Servidor ownCloud (WebDAV)", "#38BDF8")
        conn_outer = QVBoxLayout(body_conn)
        conn_outer.setContentsMargins(14, 12, 14, 12)
        conn_outer.setSpacing(10)

        lbl_conn_hint = QLabel(
            "Ingrese la dirección IP fija o URL de su servidor ownCloud, la carpeta destino y sus credenciales. "
            "Use la misma configuración en su PC de escritorio y en su portátil para compartir una fuente común de datos."
        )
        lbl_conn_hint.setObjectName("kvKeyLabel")
        lbl_conn_hint.setWordWrap(True)
        conn_outer.addWidget(lbl_conn_hint)

        form_conn = QFormLayout()
        form_conn.setSpacing(8)
        form_conn.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.edit_server_url = QLineEdit()
        self.edit_server_url.setPlaceholderText("Ej: https://192.168.1.50/owncloud  o  http://200.x.x.x:8080/owncloud")
        form_conn.addRow("URL / IP del Servidor:", self.edit_server_url)

        self.edit_remote_folder = QLineEdit()
        self.edit_remote_folder.setPlaceholderText("Ej: ControlHVAC  o  Trabajo/ControlHVAC")
        form_conn.addRow("Carpeta en ownCloud:", self.edit_remote_folder)

        self.edit_username = QLineEdit()
        self.edit_username.setPlaceholderText("Usuario de ownCloud")
        form_conn.addRow("Usuario:", self.edit_username)

        pwd_row = QHBoxLayout()
        pwd_row.setContentsMargins(0, 0, 0, 0)
        pwd_row.setSpacing(6)
        self.edit_password = QLineEdit()
        self.edit_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit_password.setPlaceholderText("Contraseña o Contraseña de Aplicación")
        pwd_row.addWidget(self.edit_password, 1)

        self.btn_toggle_pwd = QPushButton("Mostrar")
        self.btn_toggle_pwd.setCheckable(True)
        self.btn_toggle_pwd.setFixedWidth(84)
        self.btn_toggle_pwd.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_toggle_pwd.toggled.connect(self._toggle_password_visibility)
        pwd_row.addWidget(self.btn_toggle_pwd)
        form_conn.addRow("Contraseña:", pwd_row)

        self.edit_device_name = QLineEdit()
        self.edit_device_name.setPlaceholderText("Ej: PC-Escritorio o Portatil-Terreno")
        form_conn.addRow("Nombre de este Equipo:", self.edit_device_name)

        conn_outer.addLayout(form_conn)

        self.chk_ignore_ssl = QCheckBox(
            "Ignorar errores de certificado SSL (recomendado para servidor con IP fija y certificado autofirmado)"
        )
        conn_outer.addWidget(self.chk_ignore_ssl)

        conn_btn_row = QHBoxLayout()
        conn_btn_row.setSpacing(8)

        self.btn_save_cfg = QPushButton("  Guardar Configuración")
        self.btn_save_cfg.setObjectName("primaryButton")
        self.btn_save_cfg.setIcon(IconManager.get_icon("save.svg", "#050B14"))
        self.btn_save_cfg.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_save_cfg.clicked.connect(self._save_config_clicked)
        conn_btn_row.addWidget(self.btn_save_cfg)

        self.btn_test_conn = QPushButton("  Probar Conexión")
        self.btn_test_conn.setIcon(IconManager.get_icon("check.svg", "#10B981"))
        self.btn_test_conn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_test_conn.clicked.connect(self._test_connection_clicked)
        conn_btn_row.addWidget(self.btn_test_conn)

        conn_btn_row.addStretch()
        conn_outer.addLayout(conn_btn_row)

        layout.addWidget(card_conn)

        # --- Card 2: Opciones de Sincronización y Conflictos ---
        card_opts, body_opts = _create_section_card("2. Opciones de Sincronización y Resolución de Conflictos", "#8B5CF6")
        opts_layout = QVBoxLayout(body_opts)
        opts_layout.setContentsMargins(14, 12, 14, 12)
        opts_layout.setSpacing(8)

        policy_row = QHBoxLayout()
        lbl_policy = QLabel("Si un archivo fue modificado en ambos equipos:")
        lbl_policy.setObjectName("kvKeyLabel")
        self.combo_conflict = QComboBox()
        self.combo_conflict.addItem("Conservar la versión más reciente (Recomendado)", "newest")
        self.combo_conflict.addItem("Priorizar este equipo (Local sobrescribe servidor)", "local")
        self.combo_conflict.addItem("Priorizar servidor ownCloud (Servidor sobrescribe local)", "remote")
        policy_row.addWidget(lbl_policy)
        policy_row.addWidget(self.combo_conflict, 1)
        opts_layout.addLayout(policy_row)

        self.chk_include_media = QCheckBox(
            "Incluir fotografías, archivos adjuntos y documentos de librería técnica (photos, attachments, library/files)"
        )
        opts_layout.addWidget(self.chk_include_media)

        self.chk_safety_backup = QCheckBox(
            "Crear respaldo preventivo local (.zip) antes de sobrescribir o eliminar archivos locales"
        )
        opts_layout.addWidget(self.chk_safety_backup)

        self.chk_auto_startup = QCheckBox(
            "Sincronizar automáticamente en segundo plano al iniciar la aplicación"
        )
        opts_layout.addWidget(self.chk_auto_startup)

        self.chk_auto_exit = QCheckBox(
            "Sincronizar automáticamente al cerrar la aplicación (sube sus últimos cambios)"
        )
        opts_layout.addWidget(self.chk_auto_exit)

        layout.addWidget(card_opts)

        # --- Card 3: Acciones de Sincronización ---
        card_actions, body_actions = _create_section_card("3. Ejecutar Sincronización", "#10B981")
        act_layout = QVBoxLayout(body_actions)
        act_layout.setContentsMargins(14, 12, 14, 12)
        act_layout.setSpacing(10)

        lbl_act_hint = QLabel(
            "• Sincronizar Ahora (Bidireccional): mantiene sincronizados los cambios de ambos equipos automáticamente.\n"
            "• Subir Todo / Descargar Todo: fuerza una copia espejo en una sola dirección (útil para la configuración inicial de un equipo nuevo)."
        )
        lbl_act_hint.setObjectName("kvKeyLabel")
        lbl_act_hint.setWordWrap(True)
        act_layout.addWidget(lbl_act_hint)

        # Primary sync buttons row
        btn_row1 = QHBoxLayout()
        btn_row1.setSpacing(8)

        self.btn_sync_now = QPushButton("  Sincronizar Ahora (Bidireccional)")
        self.btn_sync_now.setObjectName("primaryButton")
        self.btn_sync_now.setMinimumHeight(38)
        self.btn_sync_now.setIcon(IconManager.get_icon("refresh.svg", "#050B14"))
        self.btn_sync_now.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_sync_now.clicked.connect(lambda: self._start_sync("bidirectional"))
        btn_row1.addWidget(self.btn_sync_now, 2)

        self.btn_preview = QPushButton("  Analizar Cambios")
        self.btn_preview.setMinimumHeight(38)
        self.btn_preview.setIcon(IconManager.get_icon("search.svg", "#38BDF8"))
        self.btn_preview.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_preview.clicked.connect(self._preview_changes_clicked)
        btn_row1.addWidget(self.btn_preview, 1)

        act_layout.addLayout(btn_row1)

        # Secondary directional buttons row
        btn_row2 = QHBoxLayout()
        btn_row2.setSpacing(8)

        self.btn_upload_all = QPushButton("  Subir Todo a ownCloud (Local → Servidor)")
        self.btn_upload_all.setIcon(IconManager.get_icon("arrow_up.svg", "#F59E0B"))
        self.btn_upload_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_upload_all.clicked.connect(self._upload_all_clicked)
        btn_row2.addWidget(self.btn_upload_all)

        self.btn_download_all = QPushButton("  Descargar Todo desde ownCloud (Servidor → Local)")
        self.btn_download_all.setIcon(IconManager.get_icon("arrow_down.svg", "#38BDF8"))
        self.btn_download_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_download_all.clicked.connect(self._download_all_clicked)
        btn_row2.addWidget(self.btn_download_all)

        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.setObjectName("dangerButton")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_cancel.clicked.connect(self._cancel_operation)
        btn_row2.addWidget(self.btn_cancel)

        act_layout.addLayout(btn_row2)

        # Progress bar + status
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("Listo para sincronizar")
        act_layout.addWidget(self.progress_bar)

        # Activity Log
        lbl_log = QLabel("Registro de actividad:")
        lbl_log.setObjectName("kvKeyLabel")
        act_layout.addWidget(lbl_log)

        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMinimumHeight(120)
        self.txt_log.setMaximumHeight(165)
        self.txt_log.setPlaceholderText("Aquí aparecerá el detalle de las pruebas de conexión y sincronizaciones...")
        act_layout.addWidget(self.txt_log)

        layout.addWidget(card_actions)
        layout.addStretch()

        scroll.setWidget(content)
        root_layout.addWidget(scroll)

    # ------------------------------------------------------------------
    # Config Loading / Saving
    # ------------------------------------------------------------------

    def _load_config_into_ui(self):
        cfg = self.sync_service.load_config()
        self.edit_server_url.setText(cfg.server_url)
        self.edit_remote_folder.setText(cfg.remote_folder or "ControlHVAC")
        self.edit_username.setText(cfg.username)
        self.edit_password.setText(cfg.password)
        self.edit_device_name.setText(cfg.device_name)
        self.chk_ignore_ssl.setChecked(bool(cfg.ignore_ssl_errors))

        idx = self.combo_conflict.findData(cfg.conflict_policy)
        self.combo_conflict.setCurrentIndex(idx if idx >= 0 else 0)

        self.chk_include_media.setChecked(bool(cfg.include_media))
        self.chk_safety_backup.setChecked(bool(cfg.create_safety_backup))
        self.chk_auto_startup.setChecked(bool(cfg.auto_sync_startup))
        self.chk_auto_exit.setChecked(bool(cfg.auto_sync_exit))

        self._refresh_status_banner(cfg)

    def _collect_config_from_ui(self) -> SyncConfig:
        prev = self.sync_service.sync_config
        cfg = SyncConfig(
            enabled=bool(self.edit_server_url.text().strip() and self.edit_username.text().strip()),
            server_url=self.edit_server_url.text().strip(),
            username=self.edit_username.text().strip(),
            password=self.edit_password.text(),
            remote_folder=self.edit_remote_folder.text().strip() or "ControlHVAC",
            ignore_ssl_errors=self.chk_ignore_ssl.isChecked(),
            conflict_policy=self.combo_conflict.currentData() or "newest",
            include_media=self.chk_include_media.isChecked(),
            create_safety_backup=self.chk_safety_backup.isChecked(),
            auto_sync_startup=self.chk_auto_startup.isChecked(),
            auto_sync_exit=self.chk_auto_exit.isChecked(),
            device_name=self.edit_device_name.text().strip(),
            last_sync_at=prev.last_sync_at,
            last_sync_status=prev.last_sync_status,
            last_sync_summary=prev.last_sync_summary,
            last_remote_updated_at=prev.last_remote_updated_at,
            last_remote_updated_by=prev.last_remote_updated_by,
        )
        return cfg

    def _refresh_status_banner(self, cfg: SyncConfig):
        if not cfg.is_configured:
            self.lbl_status_title.setText("Sincronización ownCloud — Sin configurar")
            self.lbl_status_title.setStyleSheet("font-size: 13px; font-weight: 700; color: #F59E0B; background: transparent;")
            self.lbl_status_detail.setText(
                f"Carpeta local activa: {self.config.data_dir or 'No seleccionada'}\n"
                "Complete los datos del servidor ownCloud y presione 'Probar Conexión'."
            )
            return

        if cfg.last_sync_status == "OK":
            color = "#10B981"
            state_txt = f"Sincronizado ({cfg.last_sync_at})"
        elif cfg.last_sync_status == "CON_ERRORES":
            color = "#F59E0B"
            state_txt = f"Última sincronización con avisos ({cfg.last_sync_at})"
        elif cfg.last_sync_status == "CANCELADO":
            color = "#94A3B8"
            state_txt = f"Última sincronización cancelada ({cfg.last_sync_at})"
        else:
            color = "#38BDF8"
            state_txt = "Configurado (pendiente de primera sincronización)"

        self.lbl_status_title.setText(f"●  ownCloud: {state_txt}")
        self.lbl_status_title.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {color}; background: transparent;")

        details = [f"Servidor: {cfg.server_url}   |   Carpeta remota: /{cfg.remote_folder}"]
        if cfg.last_sync_summary:
            details.append(f"Último resultado: {cfg.last_sync_summary}")
        if cfg.last_remote_updated_by:
            when_str = f" ({cfg.last_remote_updated_at})" if cfg.last_remote_updated_at else ""
            details.append(f"Última actualización en servidor por: {cfg.last_remote_updated_by}{when_str}")
        self.lbl_status_detail.setText("\n".join(details))

    def _toggle_password_visibility(self, checked: bool):
        if checked:
            self.edit_password.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_toggle_pwd.setText("Ocultar")
        else:
            self.edit_password.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_toggle_pwd.setText("Mostrar")

    def _append_log(self, msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.txt_log.appendPlainText(f"[{ts}] {msg}")

    def _set_busy(self, busy: bool, status_text: str = ""):
        for w in (
            self.edit_server_url,
            self.edit_remote_folder,
            self.edit_username,
            self.edit_password,
            self.edit_device_name,
            self.chk_ignore_ssl,
            self.combo_conflict,
            self.chk_include_media,
            self.chk_safety_backup,
            self.chk_auto_startup,
            self.chk_auto_exit,
            self.btn_save_cfg,
            self.btn_test_conn,
            self.btn_sync_now,
            self.btn_preview,
            self.btn_upload_all,
            self.btn_download_all,
        ):
            w.setEnabled(not busy)

        self.btn_cancel.setEnabled(busy)
        if busy:
            self.progress_bar.setRange(0, 0)  # Indeterminate until file count is known
            if status_text:
                self.progress_bar.setFormat(status_text)
        else:
            self.progress_bar.setRange(0, 100)
            if status_text:
                self.progress_bar.setFormat(status_text)

    def _validate_inputs(self, require_data_dir: bool = False) -> Optional[SyncConfig]:
        cfg = self._collect_config_from_ui()
        if not cfg.server_url:
            QMessageBox.warning(self, "Datos Incompletos", "Debe ingresar la URL o dirección IP del servidor ownCloud.")
            self.edit_server_url.setFocus()
            return None
        if not cfg.username:
            QMessageBox.warning(self, "Datos Incompletos", "Debe ingresar el usuario de ownCloud.")
            self.edit_username.setFocus()
            return None
        if not cfg.password:
            QMessageBox.warning(self, "Datos Incompletos", "Debe ingresar la contraseña de ownCloud.")
            self.edit_password.setFocus()
            return None
        if require_data_dir and (not self.config.data_dir or not os.path.isdir(self.config.data_dir)):
            QMessageBox.warning(self, "Carpeta de Datos", "No hay una carpeta local de datos válida seleccionada.")
            return None
        return cfg

    # ------------------------------------------------------------------
    # Button Handlers
    # ------------------------------------------------------------------

    def _save_config_clicked(self):
        cfg = self._collect_config_from_ui()
        self.sync_service.save_config(cfg)
        self._refresh_status_banner(cfg)
        if hasattr(self.main_window, "update_sync_status_bar"):
            self.main_window.update_sync_status_bar()
        self._append_log("Configuración de sincronización guardada localmente.")
        QMessageBox.information(
            self,
            "Configuración Guardada",
            "La configuración de sincronización con ownCloud se guardó correctamente en este equipo.",
        )

    def _test_connection_clicked(self, create_folder: bool = False):
        cfg = self._validate_inputs(require_data_dir=False)
        if not cfg:
            return
        self.sync_service.save_config(cfg)
        self._refresh_status_banner(cfg)
        if hasattr(self.main_window, "update_sync_status_bar"):
            self.main_window.update_sync_status_bar()

        self.txt_log.clear()
        self._set_busy(True, "Conectando con ownCloud...")
        self._launch_worker("test", cfg, create_folder_if_missing=create_folder)

    def _preview_changes_clicked(self):
        cfg = self._validate_inputs(require_data_dir=True)
        if not cfg:
            return
        self.sync_service.save_config(cfg)
        self.txt_log.clear()
        self._set_busy(True, "Analizando cambios con ownCloud...")
        self._launch_worker("plan", cfg, mode="bidirectional")

    def _upload_all_clicked(self):
        cfg = self._validate_inputs(require_data_dir=True)
        if not cfg:
            return
        reply = QMessageBox.question(
            self,
            "Confirmar Subida Completa (Local → ownCloud)",
            f"Esta acción subirá todos los datos de este equipo a la carpeta '/{cfg.remote_folder}' en ownCloud "
            "y eliminará en el servidor los archivos que ya no existan aquí.\n\n"
            "¿Desea continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._start_sync("upload")

    def _download_all_clicked(self):
        cfg = self._validate_inputs(require_data_dir=True)
        if not cfg:
            return
        reply = QMessageBox.question(
            self,
            "Confirmar Descarga Completa (ownCloud → Local)",
            f"Esta acción reemplazará los datos locales con los archivos almacenados en '/{cfg.remote_folder}' de ownCloud.\n"
            + ("Se creará primero un respaldo preventivo local automático (.zip).\n\n" if cfg.create_safety_backup else "\n")
            + "¿Desea continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._start_sync("download")

    def _start_sync(self, mode: str):
        cfg = self._validate_inputs(require_data_dir=True)
        if not cfg:
            return
        self.sync_service.save_config(cfg)
        self.txt_log.clear()
        mode_labels = {
            "bidirectional": "Sincronizando bidireccionalmente con ownCloud...",
            "upload": "Subiendo datos locales a ownCloud...",
            "download": "Descargando datos desde ownCloud...",
        }
        self._set_busy(True, mode_labels.get(mode, "Sincronizando..."))
        self._launch_worker("sync", cfg, mode=mode)

    def _cancel_operation(self):
        if self.worker and self.worker.isRunning():
            self.worker.request_cancel()
            self._append_log("Solicitando cancelación... esperando a terminar el archivo actual.")
            self.btn_cancel.setEnabled(False)

    def _launch_worker(
        self,
        action: str,
        cfg: SyncConfig,
        mode: str = "bidirectional",
        create_folder_if_missing: bool = False,
    ):
        self.worker = OwnCloudSyncThread(
            sync_service=self.sync_service,
            action=action,
            data_dir=self.config.data_dir or "",
            cfg=cfg,
            mode=mode,
            create_folder_if_missing=create_folder_if_missing,
            parent=self,
        )
        self.worker.progress.connect(self._on_worker_progress)
        self.worker.log_message.connect(self._append_log)
        self.worker.finished_result.connect(self._on_worker_finished)
        self.worker.failed.connect(self._on_worker_failed)
        self.worker.start()

    # ------------------------------------------------------------------
    # Worker Signal Handlers
    # ------------------------------------------------------------------

    def _on_worker_progress(self, current: int, total: int, message: str):
        if total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(current)
            self.progress_bar.setFormat(f"{current}/{total} — {message}")
        else:
            self.progress_bar.setFormat(message)

    def _on_worker_failed(self, action: str, error_msg: str):
        self._set_busy(False, "Error en la operación")
        self.progress_bar.setValue(0)
        self._append_log(f"ERROR: {error_msg}")
        QMessageBox.critical(self, "Error de Sincronización ownCloud", error_msg)

    def _on_worker_finished(self, action: str, result: dict):
        self._set_busy(False, "Operación completada")
        self.progress_bar.setValue(100)

        if action == "test":
            endpoint = result.get("endpoint", "")
            folder = result.get("remote_folder", "")
            exists = result.get("folder_exists", False)
            created = result.get("folder_created", False)
            m_info = result.get("manifest_info")

            self._append_log(f"✓ Conexión WebDAV exitosa: {endpoint}")
            if created:
                self._append_log(f"✓ Carpeta remota '/{folder}' creada correctamente en ownCloud.")
            elif exists:
                self._append_log(f"✓ Carpeta remota '/{folder}' encontrada en ownCloud.")
                if m_info:
                    self._append_log(
                        f"  Manifiesto detectado: {m_info.get('files_count', 0)} archivos "
                        f"(última actualización por {m_info.get('updated_by') or 'N/D'})."
                    )
            else:
                self._append_log(f"ℹ La carpeta '/{folder}' aún no existe en ownCloud.")
                reply = QMessageBox.question(
                    self,
                    "Conexión Exitosa — Crear Carpeta Remota",
                    f"¡Conexión verificada correctamente con ownCloud!\n\n"
                    f"La carpeta remota '/{folder}' todavía no existe en el servidor.\n"
                    "¿Desea crearla ahora?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    self._test_connection_clicked(create_folder=True)
                return

            extra = ""
            if m_info:
                extra = (
                    f"\n\nDatos existentes en servidor:\n"
                    f"• Archivos sincronizados: {m_info.get('files_count', 0)}\n"
                    f"• Último equipo: {m_info.get('updated_by') or 'Desconocido'}"
                )
            QMessageBox.information(
                self,
                "Conexión Exitosa",
                f"Conexión con ownCloud verificada correctamente.\n\n"
                f"• Punto WebDAV: {endpoint}\n"
                f"• Carpeta remota: /{folder} ({'creada ahora' if created else 'disponible'}){extra}",
            )

        elif action == "plan":
            ups = result.get("uploads", [])
            downs = result.get("downloads", [])
            del_r = result.get("delete_remote", [])
            del_l = result.get("delete_local", [])
            confs = result.get("conflicts", [])
            unch = result.get("unchanged", 0)

            self._append_log("─── Resumen de Análisis (sin aplicar cambios) ───")
            self._append_log(f"  ↑ Archivos a subir: {len(ups)}")
            self._append_log(f"  ↓ Archivos a descargar: {len(downs)}")
            self._append_log(f"  🗑 Archivos a eliminar en servidor: {len(del_r)}")
            self._append_log(f"  🗑 Archivos a eliminar localmente: {len(del_l)}")
            self._append_log(f"  ⚠ Conflictos resueltos por política: {len(confs)}")
            self._append_log(f"  = Archivos idénticos sin cambios: {unch}")

            for c in confs[:15]:
                self._append_log(f"    Conflicto [{c['resolution']}]: {c['path']} ({c['reason']})")

            total_pending = len(ups) + len(downs) + len(del_r) + len(del_l)
            if total_pending == 0:
                QMessageBox.information(
                    self,
                    "Análisis Completado",
                    f"No hay diferencias pendientes.\nTodos los archivos ({unch}) coinciden entre este equipo y ownCloud.",
                )
            else:
                QMessageBox.information(
                    self,
                    "Análisis de Cambios Pendientes",
                    f"Se detectaron {total_pending} cambio(s) pendiente(s):\n\n"
                    f"• Subir a ownCloud: {len(ups)}\n"
                    f"• Descargar desde ownCloud: {len(downs)}\n"
                    f"• Eliminar en servidor: {len(del_r)}\n"
                    f"• Eliminar localmente: {len(del_l)}\n"
                    f"• Conflictos detectados: {len(confs)}\n"
                    f"• Sin cambios: {unch}\n\n"
                    "Presione 'Sincronizar Ahora (Bidireccional)' para aplicarlos.",
                )

        elif action == "sync":
            cfg = self.sync_service.load_config()
            self._refresh_status_banner(cfg)
            if hasattr(self.main_window, "update_sync_status_bar"):
                self.main_window.update_sync_status_bar()

            # Reload MainWindow services & views if local data changed
            if result.get("local_changed"):
                self._append_log("Recargando datos y vistas de la aplicación con los cambios descargados...")
                self._reload_main_window()

            if result.get("cancelled"):
                self._append_log("⚠ Sincronización cancelada por el usuario. El avance parcial fue registrado.")
                QMessageBox.warning(
                    self,
                    "Sincronización Cancelada",
                    "La sincronización fue detenida antes de finalizar.\n"
                    "Los archivos transferidos hasta el momento quedaron guardados y puede reanudar en cualquier momento.",
                )
                return

            errs = result.get("errors", [])
            summary = result.get("summary", "Sin cambios")
            snap = result.get("safety_backup_path", "")
            self._append_log(f"✓ Sincronización finalizada: {summary}")
            if snap:
                self._append_log(f"🛡 Respaldo preventivo creado: {snap}")

            if errs:
                err_preview = "\n".join(errs[:8])
                QMessageBox.warning(
                    self,
                    "Sincronización Completada con Avisos",
                    f"La sincronización terminó con {len(errs)} error(es):\n\n"
                    f"Resumen: {summary}\n\n"
                    f"Errores:\n{err_preview}",
                )
            else:
                snap_txt = f"\n\n🛡 Respaldo preventivo local:\n{os.path.basename(snap)}" if snap else ""
                QMessageBox.information(
                    self,
                    "Sincronización Exitosa",
                    f"¡Datos sincronizados correctamente con ownCloud!\n\n"
                    f"• Subidos al servidor: {result.get('uploaded', 0)}\n"
                    f"• Descargados a este equipo: {result.get('downloaded', 0)}\n"
                    f"• Eliminados en servidor: {result.get('deleted_remote', 0)}\n"
                    f"• Eliminados localmente: {result.get('deleted_local', 0)}\n"
                    f"• Sin cambios: {result.get('unchanged', 0)}{snap_txt}",
                )

    def _reload_main_window(self):
        mw = self.main_window
        if hasattr(mw, "_initialize_services") and hasattr(mw, "_create_views"):
            mw._initialize_services()
            mw._create_views()
            active_sec = getattr(mw.sidebar, "active_section", None) or "dashboard"
            mw._switch_view(active_sec)
        if hasattr(mw, "sidebar") and hasattr(mw, "state_manager"):
            mw.sidebar.update_logo(mw.state_manager.get_logo_path())
