"""
OwnCloud / Nextcloud WebDAV Synchronization Service for ControlHVAC CMMS.

Provides bidirectional, upload-mirror, and download-mirror synchronization
between the local ControlHVAC workspace directory and a remote folder on an
ownCloud/Nextcloud server (including fixed-IP and self-signed SSL servers),
using only Python's standard library.
"""
from __future__ import annotations

import base64
import email.utils
import hashlib
import json
import os
import shutil
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from src.app.config import AppConfig


SYNC_MANIFEST_FILENAME = ".controlhvac_sync_manifest.json"
SYNC_CONFIG_FILENAME = "owncloud_sync.json"
SYNC_STATES_DIRNAME = "sync_states"

EXCLUDED_DIRS = {"backups", ".git", "__pycache__"}
MEDIA_DIRS = {"photos", "attachments", "library/files"}
EXCLUDED_FILE_NAMES = {
    SYNC_MANIFEST_FILENAME,
    "backup_manifest.json",
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
}
EXCLUDED_EXTENSIONS = (".tmp", ".bak", ".lock", "~", ".sync_tmp")

DEFAULT_BOILERPLATE_FILES = {
    "clients/index.json",
    "equipment/index.json",
    "incidents/index.json",
    "work_orders/index.json",
    "technicians/index.json",
    "library/index.json",
    "library/documents.json",
    "inventory/tools.json",
    "inventory/spare_parts.json",
    "inventory/movements.json",
    "maintenance_schedules/schedules.json",
}

PRESERVED_TOP_DIRS = {
    "clients",
    "equipment",
    "incidents",
    "work_orders",
    "maintenance_schedules",
    "inventory",
    "technicians",
    "library",
    "photos",
    "attachments",
    "config",
    "backups",
}

_OBFUSCATION_KEY = b"ControlHVAC-OwnCloud-LocalKey-v1"


def _obfuscate_secret(plain: str) -> str:
    """Lightly obfuscate password before storing in local user config (0o600)."""
    if not plain:
        return ""
    raw = plain.encode("utf-8")
    xored = bytes(b ^ _OBFUSCATION_KEY[i % len(_OBFUSCATION_KEY)] for i, b in enumerate(raw))
    return "enc:v1:" + base64.b64encode(xored).decode("ascii")


def _deobfuscate_secret(stored: str) -> str:
    """Decode obfuscated password stored in local user config."""
    if not stored:
        return ""
    if stored.startswith("enc:v1:"):
        try:
            xored = base64.b64decode(stored[7:].encode("ascii"))
            raw = bytes(b ^ _OBFUSCATION_KEY[i % len(_OBFUSCATION_KEY)] for i, b in enumerate(xored))
            return raw.decode("utf-8")
        except Exception:
            return ""
    return stored


def _compute_file_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_empty_boilerplate_file(rel_path: str, abs_path: str, size: int) -> bool:
    """Detect freshly initialized empty JSON files ({} or []) so a brand-new PC doesn't overwrite server data."""
    norm = rel_path.replace("\\", "/")
    if norm not in DEFAULT_BOILERPLATE_FILES:
        return False
    if size > 16:
        return False
    try:
        with open(abs_path, "rb") as f:
            content = f.read(32).strip()
        return content in (b"{}", b"[]", b"")
    except OSError:
        return False


def _is_media_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").strip("/")
    return (
        norm == "photos" or norm.startswith("photos/")
        or norm == "attachments" or norm.startswith("attachments/")
        or norm == "library/files" or norm.startswith("library/files/")
    )


def _normalize_remote_folder(folder: str) -> str:
    cleaned = (folder or "").strip().replace("\\", "/")
    parts = [p for p in cleaned.split("/") if p and p not in (".", "..")]
    return "/".join(parts) if parts else "ControlHVAC"


def _normalize_server_url(url: str) -> str:
    cleaned = (url or "").strip().rstrip("/")
    if not cleaned:
        return ""
    if "://" not in cleaned:
        # Default to https:// unless port 80/8080 explicitly used
        lower = cleaned.lower()
        if ":80/" in lower or lower.endswith(":80") or ":8080" in lower:
            cleaned = "http://" + cleaned
        else:
            cleaned = "https://" + cleaned
    return cleaned


@dataclass
class SyncConfig:
    enabled: bool = False
    server_url: str = ""
    username: str = ""
    password: str = ""
    remote_folder: str = "ControlHVAC"
    ignore_ssl_errors: bool = False
    conflict_policy: str = "newest"  # "newest" | "local" | "remote"
    include_media: bool = True
    create_safety_backup: bool = True
    auto_sync_startup: bool = False
    auto_sync_exit: bool = False
    device_name: str = ""
    last_sync_at: str = ""
    last_sync_status: str = ""
    last_sync_summary: str = ""
    last_remote_updated_at: str = ""
    last_remote_updated_by: str = ""
    timeout_seconds: int = 30

    def __post_init__(self):
        if not self.device_name:
            try:
                self.device_name = socket.gethostname() or "Equipo-Local"
            except Exception:
                self.device_name = "Equipo-Local"
        self.remote_folder = _normalize_remote_folder(self.remote_folder)

    @property
    def is_configured(self) -> bool:
        return bool(self.server_url.strip() and self.username.strip() and self.password)

    def to_storage_dict(self) -> dict:
        data = asdict(self)
        data["password"] = _obfuscate_secret(self.password)
        return data

    @classmethod
    def from_storage_dict(cls, data: dict) -> SyncConfig:
        valid = {k: v for k, v in (data or {}).items() if k in cls.__annotations__}
        if "password" in valid:
            valid["password"] = _deobfuscate_secret(str(valid["password"] or ""))
        return cls(**valid)


class OwnCloudError(Exception):
    """User-friendly OwnCloud/WebDAV error."""


class _WebDAVRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Preserve HTTP method (PROPFIND/PUT/MKCOL/DELETE), body, and auth on same-host redirects."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old_parsed = urllib.parse.urlparse(req.full_url)
        new_parsed = urllib.parse.urlparse(newurl)
        new_headers = {
            k: v for k, v in req.header_items()
            if k.lower() not in ("content-length", "host")
        }
        # Only forward Authorization if host matches (e.g. http -> https upgrade)
        if old_parsed.hostname != new_parsed.hostname:
            new_headers = {k: v for k, v in new_headers.items() if k.lower() != "authorization"}

        return urllib.request.Request(
            newurl,
            data=req.data,
            headers=new_headers,
            origin_req_host=req.origin_req_host,
            unverifiable=True,
            method=req.get_method(),
        )


class OwnCloudWebDAVClient:
    """Lightweight WebDAV client tailored for ownCloud and Nextcloud."""

    def __init__(self, config: SyncConfig):
        self.config = config
        self.server_url = _normalize_server_url(config.server_url)
        self.username = (config.username or "").strip()
        self.password = config.password or ""
        self.remote_folder = _normalize_remote_folder(config.remote_folder)
        self.timeout = max(10, int(config.timeout_seconds or 30))

        self._auth_header = self._build_auth_header(self.username, self.password)
        self._ssl_ctx = self._build_ssl_context(config.ignore_ssl_errors)
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=self._ssl_ctx),
            _WebDAVRedirectHandler(),
        )
        self._webdav_root: Optional[str] = None
        self._known_dirs: Set[str] = set()

    @staticmethod
    def _build_auth_header(username: str, password: str) -> str:
        token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
        return f"Basic {token}"

    @staticmethod
    def _build_ssl_context(ignore_ssl_errors: bool) -> ssl.SSLContext:
        if ignore_ssl_errors:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            return ctx
        return ssl.create_default_context()

    def _encode_rel_path(self, rel_path: str) -> str:
        parts = [p for p in rel_path.replace("\\", "/").split("/") if p]
        return "/".join(urllib.parse.quote(p, safe="") for p in parts)

    def _full_url(self, rel_path: str = "", is_dir: bool = False) -> str:
        if not self._webdav_root:
            self.resolve_endpoint()
        base = self._webdav_root.rstrip("/")
        folder_enc = self._encode_rel_path(self.remote_folder)
        rel_enc = self._encode_rel_path(rel_path) if rel_path else ""
        parts = [base]
        if folder_enc:
            parts.append(folder_enc)
        if rel_enc:
            parts.append(rel_enc)
        url = "/".join(parts)
        if is_dir and not url.endswith("/"):
            url += "/"
        return url

    def _request(
        self,
        method: str,
        url: str,
        data: Optional[bytes] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Tuple[int, bytes, Dict[str, str]]:
        req_headers = {
            "Authorization": self._auth_header,
            "User-Agent": "ControlHVAC-CMMS-Sync/1.0",
        }
        if headers:
            req_headers.update(headers)
        if data is not None and "Content-Length" not in req_headers:
            req_headers["Content-Length"] = str(len(data))

        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                status = getattr(resp, "status", resp.getcode())
                body = resp.read()
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                return status, body, resp_headers
        except urllib.error.HTTPError as e:
            body = b""
            try:
                body = e.read()
            except Exception:
                pass
            resp_headers = {k.lower(): v for k, v in (e.headers.items() if e.headers else [])}
            return e.code, body, resp_headers
        except ssl.SSLCertVerificationError as e:
            raise OwnCloudError(
                "Error de certificado SSL. Si su servidor ownCloud usa IP fija con certificado "
                "autofirmado, active la casilla 'Ignorar errores de certificado SSL' y vuelva a intentar."
            ) from e
        except ssl.SSLError as e:
            raise OwnCloudError(
                f"Error SSL/TLS al conectar con el servidor ({e}). "
                "Si el servidor usa HTTP sin cifrar use http://, o si usa certificado autofirmado "
                "active 'Ignorar errores de certificado SSL'."
            ) from e
        except urllib.error.URLError as e:
            reason = e.reason
            if isinstance(reason, ssl.SSLError):
                raise OwnCloudError(
                    "Error de certificado SSL. Si su servidor ownCloud usa IP fija con certificado "
                    "autofirmado, active la casilla 'Ignorar errores de certificado SSL'."
                ) from e
            if isinstance(reason, socket.timeout):
                raise OwnCloudError(
                    f"Tiempo de espera agotado al conectar con {self.server_url}. "
                    "Verifique que el servidor esté encendido y accesible desde esta red."
                ) from e
            raise OwnCloudError(
                f"No se pudo conectar con el servidor ({reason}). "
                "Verifique la dirección IP/URL, el puerto y su conexión de red."
            ) from e
        except socket.timeout as e:
            raise OwnCloudError(
                f"Tiempo de espera agotado comunicándose con {self.server_url}."
            ) from e
        except Exception as e:
            raise OwnCloudError(f"Error de red inesperado: {e}") from e

    def resolve_endpoint(self) -> str:
        """Auto-detect ownCloud/Nextcloud WebDAV endpoint and validate authentication."""
        if not self.server_url:
            raise OwnCloudError("Debe ingresar la URL o dirección IP del servidor ownCloud.")
        if not self.username or not self.password:
            raise OwnCloudError("Debe ingresar el usuario y la contraseña de ownCloud.")

        lower = self.server_url.lower()
        candidates: List[str] = []
        if "/remote.php/dav/" in lower or lower.endswith("/remote.php/webdav"):
            candidates.append(self.server_url.rstrip("/"))
        else:
            user_enc = urllib.parse.quote(self.username, safe="")
            candidates.append(f"{self.server_url}/remote.php/dav/files/{user_enc}")
            candidates.append(f"{self.server_url}/remote.php/webdav")

        propfind_body = (
            b'<?xml version="1.0" encoding="utf-8"?>'
            b'<d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/></d:prop></d:propfind>'
        )

        last_status = 0
        for candidate in candidates:
            status, _body, _headers = self._request(
                "PROPFIND",
                candidate.rstrip("/") + "/",
                data=propfind_body,
                headers={"Depth": "0", "Content-Type": "application/xml; charset=utf-8"},
            )
            last_status = status
            if status in (200, 207):
                self._webdav_root = candidate.rstrip("/")
                return self._webdav_root
            if status == 401:
                raise OwnCloudError(
                    "Autenticación rechazada (HTTP 401). Verifique su usuario y contraseña "
                    "(si tiene 2FA activo en ownCloud, utilice una Contraseña de Aplicación)."
                )
            if status == 403:
                raise OwnCloudError(
                    "Acceso denegado (HTTP 403). Verifique los permisos del usuario en ownCloud."
                )

        if last_status == 404:
            raise OwnCloudError(
                f"No se encontró el punto de acceso WebDAV de ownCloud en '{self.server_url}' (HTTP 404). "
                "Si ownCloud está instalado en una subcarpeta, inclúyala en la URL (ej. http://IP/owncloud)."
            )
        raise OwnCloudError(
            f"El servidor respondió con un estado inesperado (HTTP {last_status}). "
            "Verifique la URL del servidor ownCloud."
        )

    def test_connection(self, create_folder_if_missing: bool = False) -> Dict[str, Any]:
        """Verify server connection, credentials, and check (or create) the remote sync folder."""
        endpoint = self.resolve_endpoint()
        folder_exists = self.remote_folder_exists()
        created = False
        if not folder_exists and create_folder_if_missing:
            self.ensure_remote_dir("")
            folder_exists = True
            created = True

        # Check if a sync manifest already exists there
        manifest_info = None
        if folder_exists:
            raw = self.get_bytes(SYNC_MANIFEST_FILENAME)
            if raw:
                try:
                    m = json.loads(raw.decode("utf-8"))
                    manifest_info = {
                        "updated_at": m.get("updated_at", ""),
                        "updated_by": m.get("updated_by", ""),
                        "files_count": len(m.get("files", {})),
                    }
                except Exception:
                    pass

        return {
            "ok": True,
            "endpoint": endpoint,
            "remote_folder": self.remote_folder,
            "folder_exists": folder_exists,
            "folder_created": created,
            "manifest_info": manifest_info,
        }

    def remote_folder_exists(self) -> bool:
        url = self._full_url("", is_dir=True)
        status, _, _ = self._request("PROPFIND", url, headers={"Depth": "0"})
        return status in (200, 207)

    def ensure_remote_dir(self, rel_dir: str) -> None:
        """Ensure the remote target folder and any nested relative directory exist via MKCOL."""
        if not self._webdav_root:
            self.resolve_endpoint()

        base_parts = [p for p in self.remote_folder.split("/") if p]
        sub_parts = [p for p in rel_dir.replace("\\", "/").split("/") if p] if rel_dir else []
        all_parts = base_parts + sub_parts

        accumulated: List[str] = []
        for part in all_parts:
            accumulated.append(part)
            key = "/".join(accumulated)
            if key in self._known_dirs:
                continue
            enc = "/".join(urllib.parse.quote(p, safe="") for p in accumulated)
            url = f"{self._webdav_root}/{enc}/"
            status, _, _ = self._request("MKCOL", url)
            if status in (200, 201, 204, 405):
                self._known_dirs.add(key)
            elif status == 401:
                raise OwnCloudError("Sesión no autorizada (HTTP 401) al crear carpeta remota.")
            elif status == 403:
                raise OwnCloudError(f"Sin permisos para crear la carpeta remota '{key}' (HTTP 403).")
            else:
                # Double check if it already exists despite non-standard status code
                chk_status, _, _ = self._request("PROPFIND", url, headers={"Depth": "0"})
                if chk_status in (200, 207):
                    self._known_dirs.add(key)
                else:
                    raise OwnCloudError(
                        f"No se pudo crear la carpeta remota '{key}' en ownCloud (HTTP {status})."
                    )

    def get_bytes(self, rel_path: str) -> Optional[bytes]:
        url = self._full_url(rel_path, is_dir=False)
        status, body, _ = self._request("GET", url)
        if status == 200:
            return body
        if status == 404:
            return None
        raise OwnCloudError(f"Error al descargar '{rel_path}' (HTTP {status}).")

    def download_file(self, rel_path: str, dest_local_path: str, remote_mtime: Optional[float] = None) -> None:
        url = self._full_url(rel_path, is_dir=False)
        os.makedirs(os.path.dirname(dest_local_path), exist_ok=True)
        temp_path = dest_local_path + ".sync_tmp"

        req = urllib.request.Request(
            url,
            headers={
                "Authorization": self._auth_header,
                "User-Agent": "ControlHVAC-CMMS-Sync/1.0",
            },
            method="GET",
        )
        try:
            with self._opener.open(req, timeout=max(self.timeout, 60)) as resp:
                status = getattr(resp, "status", resp.getcode())
                if status != 200:
                    raise OwnCloudError(f"Error al descargar '{rel_path}' (HTTP {status}).")
                with open(temp_path, "wb") as out_f:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        out_f.write(chunk)
            os.replace(temp_path, dest_local_path)
            if remote_mtime and remote_mtime > 0:
                try:
                    os.utime(dest_local_path, (remote_mtime, remote_mtime))
                except OSError:
                    pass
        except OwnCloudError:
            self._cleanup_temp(temp_path)
            raise
        except urllib.error.HTTPError as e:
            self._cleanup_temp(temp_path)
            raise OwnCloudError(f"Error HTTP {e.code} al descargar '{rel_path}'.") from e
        except Exception as e:
            self._cleanup_temp(temp_path)
            raise OwnCloudError(f"Error al descargar '{rel_path}': {e}") from e

    @staticmethod
    def _cleanup_temp(path: str) -> None:
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass

    def put_bytes(self, rel_path: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        parent = os.path.dirname(rel_path.replace("\\", "/"))
        self.ensure_remote_dir(parent)
        url = self._full_url(rel_path, is_dir=False)
        status, _, _ = self._request(
            "PUT",
            url,
            data=data,
            headers={"Content-Type": content_type},
        )
        if status not in (200, 201, 204):
            raise OwnCloudError(f"Error al subir '{rel_path}' (HTTP {status}).")

    def put_file(self, rel_path: str, local_path: str) -> None:
        parent = os.path.dirname(rel_path.replace("\\", "/"))
        self.ensure_remote_dir(parent)
        url = self._full_url(rel_path, is_dir=False)
        with open(local_path, "rb") as f:
            data = f.read()
        status, _, _ = self._request(
            "PUT",
            url,
            data=data,
            headers={"Content-Type": "application/octet-stream"},
        )
        if status not in (200, 201, 204):
            raise OwnCloudError(f"Error al subir '{rel_path}' (HTTP {status}).")

    def delete(self, rel_path: str) -> None:
        url = self._full_url(rel_path, is_dir=False)
        status, _, _ = self._request("DELETE", url)
        if status not in (200, 202, 204, 404):
            raise OwnCloudError(f"Error al eliminar '{rel_path}' en servidor (HTTP {status}).")

    def list_recursive_files(self, include_media: bool = True) -> Dict[str, Dict[str, Any]]:
        """Discover remote files via recursive Depth: 1 PROPFIND (used when no manifest exists)."""
        if not self._webdav_root:
            self.resolve_endpoint()

        files: Dict[str, Dict[str, Any]] = {}
        queue: List[str] = [""]
        visited: Set[str] = set()

        propfind_body = (
            b'<?xml version="1.0" encoding="utf-8"?>'
            b'<d:propfind xmlns:d="DAV:">'
            b'<d:prop>'
            b'<d:resourcetype/>'
            b'<d:getcontentlength/>'
            b'<d:getlastmodified/>'
            b'<d:getetag/>'
            b'</d:prop>'
            b'</d:propfind>'
        )

        root_url_path = urllib.parse.urlparse(self._full_url("", is_dir=True)).path
        root_decoded = urllib.parse.unquote(root_url_path).rstrip("/") + "/"

        while queue:
            cur_dir = queue.pop(0)
            if cur_dir in visited:
                continue
            visited.add(cur_dir)

            url = self._full_url(cur_dir, is_dir=True)
            status, body, _ = self._request(
                "PROPFIND",
                url,
                data=propfind_body,
                headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
            )
            if status == 404:
                continue
            if status not in (200, 207):
                raise OwnCloudError(f"Error al listar carpeta remota '{cur_dir or '/'}' (HTTP {status}).")

            entries = self._parse_propfind_xml(body, root_decoded)
            for rel_path, info in entries:
                if not rel_path or rel_path == cur_dir:
                    continue
                if info["is_dir"]:
                    top = rel_path.split("/")[0]
                    if top in EXCLUDED_DIRS:
                        continue
                    if not include_media and _is_media_path(rel_path):
                        continue
                    queue.append(rel_path)
                else:
                    fname = os.path.basename(rel_path)
                    if fname in EXCLUDED_FILE_NAMES or fname.endswith(EXCLUDED_EXTENSIONS):
                        continue
                    if not include_media and _is_media_path(rel_path):
                        continue
                    files[rel_path] = {
                        "sha256": "",
                        "size": info["size"],
                        "mtime": info["mtime"],
                        "etag": info["etag"],
                    }

        return files

    @staticmethod
    def _parse_propfind_xml(xml_bytes: bytes, root_decoded: str) -> List[Tuple[str, Dict[str, Any]]]:
        results: List[Tuple[str, Dict[str, Any]]] = []
        if not xml_bytes:
            return results
        try:
            tree = ET.fromstring(xml_bytes)
        except ET.ParseError:
            return results

        ns = {"d": "DAV:"}
        for resp in tree.findall("d:response", ns):
            href_el = resp.find("d:href", ns)
            if href_el is None or not href_el.text:
                continue
            href_path = urllib.parse.unquote(urllib.parse.urlparse(href_el.text).path)
            norm_href = href_path.rstrip("/")
            norm_root = root_decoded.rstrip("/")

            if norm_href == norm_root:
                continue
            if not (norm_href + "/").startswith(norm_root + "/"):
                continue

            rel_path = norm_href[len(norm_root):].lstrip("/")
            if not rel_path:
                continue

            is_dir = False
            size = 0
            mtime = 0.0
            etag = ""

            for propstat in resp.findall("d:propstat", ns):
                status_el = propstat.find("d:status", ns)
                if status_el is not None and status_el.text and " 200 " not in status_el.text:
                    continue
                prop = propstat.find("d:prop", ns)
                if prop is None:
                    continue
                rt = prop.find("d:resourcetype", ns)
                if rt is not None and rt.find("d:collection", ns) is not None:
                    is_dir = True
                cl = prop.find("d:getcontentlength", ns)
                if cl is not None and cl.text:
                    try:
                        size = int(cl.text.strip())
                    except ValueError:
                        pass
                lm = prop.find("d:getlastmodified", ns)
                if lm is not None and lm.text:
                    try:
                        dt = email.utils.parsedate_to_datetime(lm.text.strip())
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=timezone.utc)
                        mtime = dt.timestamp()
                    except Exception:
                        pass
                et = prop.find("d:getetag", ns)
                if et is not None and et.text:
                    etag = et.text.strip().strip('"')

            results.append((rel_path, {"is_dir": is_dir, "size": size, "mtime": mtime, "etag": etag}))

        return results


class OwnCloudSyncService:
    """Manages local sync configuration, baseline state, diff planning, and execution."""

    def __init__(self, app_config: AppConfig):
        self.app_config = app_config
        self._config_dir = getattr(app_config, "_config_dir", os.path.join(os.path.expanduser("~"), ".controlhvac"))
        os.makedirs(self._config_dir, exist_ok=True)
        self._sync_config_path = os.path.join(self._config_dir, SYNC_CONFIG_FILENAME)
        self._sync_states_dir = os.path.join(self._config_dir, SYNC_STATES_DIRNAME)
        os.makedirs(self._sync_states_dir, exist_ok=True)
        self._config: SyncConfig = self.load_config()

    @property
    def sync_config(self) -> SyncConfig:
        return self._config

    def load_config(self) -> SyncConfig:
        if os.path.isfile(self._sync_config_path):
            try:
                with open(self._sync_config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._config = SyncConfig.from_storage_dict(data)
                return self._config
            except Exception:
                pass
        self._config = SyncConfig()
        return self._config

    def save_config(self, cfg: SyncConfig) -> None:
        cfg.server_url = (cfg.server_url or "").strip()
        cfg.username = (cfg.username or "").strip()
        cfg.remote_folder = _normalize_remote_folder(cfg.remote_folder)
        self._config = cfg

        os.makedirs(self._config_dir, exist_ok=True)
        tmp_path = self._sync_config_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(cfg.to_storage_dict(), f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, self._sync_config_path)
        if os.name != "nt":
            try:
                os.chmod(self._sync_config_path, 0o600)
            except OSError:
                pass

    def _state_file_path(self, data_dir: str, cfg: SyncConfig) -> str:
        key_src = f"{os.path.abspath(data_dir)}|{_normalize_server_url(cfg.server_url)}|{cfg.username}|{_normalize_remote_folder(cfg.remote_folder)}"
        digest = hashlib.sha256(key_src.encode("utf-8")).hexdigest()[:24]
        return os.path.join(self._sync_states_dir, f"state_{digest}.json")

    def _load_sync_base(self, data_dir: str, cfg: SyncConfig) -> Dict[str, Dict[str, Any]]:
        path = self._state_file_path(data_dir, cfg)
        if not os.path.isfile(path):
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data.get("files", {}) if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_sync_base(self, data_dir: str, cfg: SyncConfig, files_map: Dict[str, Dict[str, Any]]) -> None:
        path = self._state_file_path(data_dir, cfg)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "data_dir": os.path.abspath(data_dir),
            "server_url": _normalize_server_url(cfg.server_url),
            "remote_folder": _normalize_remote_folder(cfg.remote_folder),
            "files": files_map,
        }
        tmp_path = path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, path)

    def scan_local_files(self, data_dir: str, include_media: bool = True) -> Dict[str, Dict[str, Any]]:
        """Walk local workspace and return rel_path -> {sha256, size, mtime, is_empty_boilerplate}."""
        files: Dict[str, Dict[str, Any]] = {}
        if not data_dir or not os.path.isdir(data_dir):
            return files

        for root, dirs, filenames in os.walk(data_dir):
            rel_root = os.path.relpath(root, data_dir).replace("\\", "/")
            if rel_root == ".":
                rel_root = ""

            # Prune excluded directories in-place
            kept_dirs = []
            for d in dirs:
                if d in EXCLUDED_DIRS:
                    continue
                sub_rel = f"{rel_root}/{d}" if rel_root else d
                if not include_media and _is_media_path(sub_rel):
                    continue
                kept_dirs.append(d)
            dirs[:] = kept_dirs

            for fname in filenames:
                if fname in EXCLUDED_FILE_NAMES or fname.endswith(EXCLUDED_EXTENSIONS):
                    continue
                abs_p = os.path.join(root, fname)
                rel_p = f"{rel_root}/{fname}" if rel_root else fname
                if not include_media and _is_media_path(rel_p):
                    continue
                try:
                    st = os.stat(abs_p)
                    sha = _compute_file_sha256(abs_p)
                    files[rel_p] = {
                        "sha256": sha,
                        "size": st.st_size,
                        "mtime": float(st.st_mtime),
                        "is_empty_boilerplate": _is_empty_boilerplate_file(rel_p, abs_p, st.st_size),
                    }
                except OSError:
                    continue

        return files

    def test_connection(
        self,
        cfg: Optional[SyncConfig] = None,
        create_folder_if_missing: bool = False,
    ) -> Dict[str, Any]:
        use_cfg = cfg or self._config
        client = OwnCloudWebDAVClient(use_cfg)
        return client.test_connection(create_folder_if_missing=create_folder_if_missing)

    def _fetch_remote_state(
        self,
        client: OwnCloudWebDAVClient,
        include_media: bool,
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Any]]:
        """Fetch remote files map.

        Returns:
            (filtered_remote_files, all_remote_manifest_files, remote_meta)
        """
        folder_exists = client.remote_folder_exists()
        if not folder_exists:
            return {}, {}, {"folder_exists": False, "used_manifest": False, "updated_at": "", "updated_by": ""}

        raw_manifest = client.get_bytes(SYNC_MANIFEST_FILENAME)
        if raw_manifest:
            try:
                manifest = json.loads(raw_manifest.decode("utf-8"))
                all_files = manifest.get("files", {}) if isinstance(manifest, dict) else {}
                filtered = {
                    k: v for k, v in all_files.items()
                    if include_media or not _is_media_path(k)
                }
                meta = {
                    "folder_exists": True,
                    "used_manifest": True,
                    "updated_at": manifest.get("updated_at", ""),
                    "updated_by": manifest.get("updated_by", ""),
                }
                return filtered, dict(all_files), meta
            except Exception:
                pass

        # Fallback: discover files directly via WebDAV PROPFIND
        discovered = client.list_recursive_files(include_media=include_media)
        meta = {
            "folder_exists": True,
            "used_manifest": False,
            "updated_at": "",
            "updated_by": "",
        }
        return discovered, dict(discovered), meta

    def plan_sync(
        self,
        data_dir: str,
        mode: str = "bidirectional",
        cfg: Optional[SyncConfig] = None,
        log_cb: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        """Analyze differences between local workspace and OwnCloud remote folder."""
        use_cfg = cfg or self._config
        if not data_dir or not os.path.isdir(data_dir):
            raise OwnCloudError("No hay una carpeta local de datos válida seleccionada.")

        client = OwnCloudWebDAVClient(use_cfg)
        if log_cb:
            log_cb("Conectando con el servidor ownCloud...")
        client.resolve_endpoint()

        if log_cb:
            log_cb("Escaneando archivos locales...")
        local_files = self.scan_local_files(data_dir, include_media=use_cfg.include_media)

        if log_cb:
            log_cb("Consultando estado de la carpeta remota en ownCloud...")
        remote_files, all_remote_manifest, remote_meta = self._fetch_remote_state(
            client, include_media=use_cfg.include_media
        )
        base_files = self._load_sync_base(data_dir, use_cfg)

        uploads: List[str] = []
        downloads: List[str] = []
        delete_remote: List[str] = []
        delete_local: List[str] = []
        conflicts: List[Dict[str, str]] = []
        unchanged = 0

        all_paths = sorted(set(local_files.keys()) | set(remote_files.keys()))

        for path in all_paths:
            loc = local_files.get(path)
            rem = remote_files.get(path)
            base = base_files.get(path)

            if mode == "upload":
                if loc and not rem:
                    uploads.append(path)
                elif rem and not loc:
                    delete_remote.append(path)
                elif loc and rem:
                    if rem.get("sha256") and loc["sha256"] == rem["sha256"]:
                        unchanged += 1
                    else:
                        uploads.append(path)
                continue

            if mode == "download":
                if rem and not loc:
                    downloads.append(path)
                elif loc and not rem:
                    delete_local.append(path)
                elif loc and rem:
                    if rem.get("sha256") and loc["sha256"] == rem["sha256"]:
                        unchanged += 1
                    else:
                        downloads.append(path)
                continue

            # --- Bidirectional 3-way sync ---
            if loc and rem:
                rem_sha = rem.get("sha256", "")
                if rem_sha and loc["sha256"] == rem_sha:
                    unchanged += 1
                    continue

                # If remote has no sha256 (PROPFIND discovery), compare size & mtime tolerance
                if not rem_sha:
                    if loc["size"] == rem.get("size") and abs(loc["mtime"] - rem.get("mtime", 0)) < 2.0:
                        unchanged += 1
                        continue

                base_sha = base.get("sha256", "") if base else ""
                loc_changed = (not base_sha) or (loc["sha256"] != base_sha)
                rem_changed = (not base_sha) or (not rem_sha) or (rem_sha != base_sha)

                if loc_changed and not rem_changed:
                    uploads.append(path)
                elif rem_changed and not loc_changed:
                    downloads.append(path)
                else:
                    # Both changed or first-time conflict (no common base)
                    # Special protection: never let an uninitialized empty local boilerplate file
                    # overwrite a populated remote file on first sync!
                    if not base and loc.get("is_empty_boilerplate") and rem.get("size", 0) > loc["size"]:
                        downloads.append(path)
                        conflicts.append({
                            "path": path,
                            "resolution": "download",
                            "reason": "Archivo local inicial vacío; se conserva versión con datos del servidor",
                        })
                    elif not base and rem.get("size", 0) <= 4 and not loc.get("is_empty_boilerplate") and loc["size"] > 4:
                        uploads.append(path)
                        conflicts.append({
                            "path": path,
                            "resolution": "upload",
                            "reason": "Archivo remoto inicial vacío; se sube versión local con datos",
                        })
                    elif use_cfg.conflict_policy == "local":
                        uploads.append(path)
                        conflicts.append({
                            "path": path,
                            "resolution": "upload",
                            "reason": "Política: priorizar equipo local",
                        })
                    elif use_cfg.conflict_policy == "remote":
                        downloads.append(path)
                        conflicts.append({
                            "path": path,
                            "resolution": "download",
                            "reason": "Política: priorizar servidor ownCloud",
                        })
                    else:
                        # "newest" policy
                        loc_t = float(loc.get("mtime", 0.0))
                        rem_t = float(rem.get("mtime", 0.0))
                        if loc_t >= rem_t:
                            uploads.append(path)
                            conflicts.append({
                                "path": path,
                                "resolution": "upload",
                                "reason": "Versión local más reciente",
                            })
                        else:
                            downloads.append(path)
                            conflicts.append({
                                "path": path,
                                "resolution": "download",
                                "reason": "Versión en ownCloud más reciente",
                            })

            elif loc and not rem:
                if base and base.get("sha256") == loc["sha256"]:
                    # Existed in last sync, unchanged locally, deleted on server -> propagate delete locally
                    delete_local.append(path)
                else:
                    # New local file (or modified locally after remote delete) -> upload
                    uploads.append(path)

            elif rem and not loc:
                rem_sha = rem.get("sha256", "")
                if base and rem_sha and base.get("sha256") == rem_sha:
                    # Existed in last sync, unchanged remotely, deleted locally -> propagate delete remotely
                    delete_remote.append(path)
                else:
                    # New remote file (or modified remotely after local delete) -> download
                    downloads.append(path)

        return {
            "mode": mode,
            "uploads": uploads,
            "downloads": downloads,
            "delete_remote": delete_remote,
            "delete_local": delete_local,
            "conflicts": conflicts,
            "unchanged": unchanged,
            "local_files": local_files,
            "remote_files": remote_files,
            "all_remote_manifest": all_remote_manifest,
            "base_files": base_files,
            "remote_meta": remote_meta,
            "client": client,
        }

    def _create_pre_sync_safety_backup(self, data_dir: str, log_cb: Optional[Callable[[str], None]] = None) -> str:
        """Create a compact safety ZIP snapshot before modifying/deleting local files."""
        try:
            from src.core.services.backup_service import BackupService
            from src.data.json_storage import JsonStorageEngine

            safety_dir = os.path.join(data_dir, "backups", "pre_sync_safety")
            os.makedirs(safety_dir, exist_ok=True)
            tag = datetime.now().strftime("%Y%m%d_%H%M%S")
            zip_path = os.path.join(safety_dir, f"pre_sync_safety_{tag}.zip")

            storage = JsonStorageEngine(data_dir)
            backup_svc = BackupService(storage)
            if log_cb:
                log_cb("Creando respaldo preventivo local antes de aplicar cambios...")
            backup_svc.create_backup(
                output_zip_path=zip_path,
                comments="Respaldo automático preventivo antes de sincronización con ownCloud",
                include_photos=False,
            )

            # Rotate: keep only the 5 most recent pre-sync backups
            try:
                existing = sorted(
                    [
                        os.path.join(safety_dir, f)
                        for f in os.listdir(safety_dir)
                        if f.endswith(".zip")
                    ],
                    key=os.path.getmtime,
                    reverse=True,
                )
                for old_file in existing[5:]:
                    try:
                        os.remove(old_file)
                    except OSError:
                        pass
            except OSError:
                pass

            return zip_path
        except Exception as e:
            if log_cb:
                log_cb(f"[Aviso] No se pudo crear respaldo preventivo: {e}")
            return ""

    @staticmethod
    def _prune_empty_parent_dirs(file_path: str, base_dir: str) -> None:
        base_abs = os.path.abspath(base_dir)
        cur = os.path.dirname(os.path.abspath(file_path))
        while cur and cur != base_abs and cur.startswith(base_abs):
            rel = os.path.relpath(cur, base_abs).replace("\\", "/")
            if rel in PRESERVED_TOP_DIRS:
                break
            try:
                if not os.listdir(cur):
                    os.rmdir(cur)
                else:
                    break
            except OSError:
                break
            cur = os.path.dirname(cur)

    def execute_sync(
        self,
        data_dir: str,
        mode: str = "bidirectional",
        cfg: Optional[SyncConfig] = None,
        progress_cb: Optional[Callable[[int, int, str], None]] = None,
        log_cb: Optional[Callable[[str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        """Run full synchronization according to the selected mode."""
        use_cfg = cfg or self._config
        plan = self.plan_sync(data_dir, mode=mode, cfg=use_cfg, log_cb=log_cb)
        client: OwnCloudWebDAVClient = plan["client"]

        uploads: List[str] = plan["uploads"]
        downloads: List[str] = plan["downloads"]
        delete_remote: List[str] = plan["delete_remote"]
        delete_local: List[str] = plan["delete_local"]
        conflicts: List[Dict[str, str]] = plan["conflicts"]
        local_files: Dict[str, Dict[str, Any]] = plan["local_files"]
        remote_files: Dict[str, Dict[str, Any]] = plan["remote_files"]
        merged_manifest_files: Dict[str, Dict[str, Any]] = dict(plan["all_remote_manifest"])
        base_files: Dict[str, Dict[str, Any]] = dict(plan["base_files"])

        # Seed merged manifest with any unchanged entries that had valid hashes
        for rel_p, loc_meta in local_files.items():
            if rel_p in remote_files and rel_p not in uploads and rel_p not in downloads:
                merged_manifest_files[rel_p] = {
                    "sha256": loc_meta["sha256"],
                    "size": loc_meta["size"],
                    "mtime": loc_meta["mtime"],
                }
                base_files[rel_p] = {
                    "sha256": loc_meta["sha256"],
                    "size": loc_meta["size"],
                    "mtime": loc_meta["mtime"],
                }

        total_ops = len(uploads) + len(downloads) + len(delete_remote) + len(delete_local)
        safety_backup_path = ""

        if total_ops == 0:
            # Ensure remote folder & manifest exist on first run even if both are synced/empty
            if not plan["remote_meta"].get("used_manifest", False):
                client.ensure_remote_dir("")
                self._upload_manifest(client, merged_manifest_files, use_cfg)
                self._save_sync_base(data_dir, use_cfg, base_files)

            now_local = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
            use_cfg.last_sync_at = now_local
            use_cfg.last_sync_status = "OK"
            use_cfg.last_sync_summary = "Todo actualizado (sin cambios pendientes)"
            use_cfg.last_remote_updated_at = plan["remote_meta"].get("updated_at", "")
            use_cfg.last_remote_updated_by = plan["remote_meta"].get("updated_by", "")
            self.save_config(use_cfg)
            if progress_cb:
                progress_cb(1, 1, "Todo está sincronizado.")
            if log_cb:
                log_cb("No hay cambios pendientes. Los datos locales y de ownCloud están idénticos.")
            return {
                "success": True,
                "cancelled": False,
                "uploaded": 0,
                "downloaded": 0,
                "deleted_remote": 0,
                "deleted_local": 0,
                "unchanged": plan["unchanged"],
                "conflicts": conflicts,
                "errors": [],
                "local_changed": False,
                "safety_backup_path": "",
                "remote_meta": plan["remote_meta"],
            }

        # Create safety backup if local files will be overwritten or deleted
        will_modify_local = bool(downloads or delete_local)
        if will_modify_local and use_cfg.create_safety_backup and local_files:
            safety_backup_path = self._create_pre_sync_safety_backup(data_dir, log_cb=log_cb)

        client.ensure_remote_dir("")

        done = 0
        uploaded_cnt = 0
        downloaded_cnt = 0
        del_remote_cnt = 0
        del_local_cnt = 0
        errors: List[str] = []
        cancelled = False

        # 1. Uploads
        for rel_p in uploads:
            if cancel_check and cancel_check():
                cancelled = True
                break
            done += 1
            if progress_cb:
                progress_cb(done, total_ops, f"Subiendo: {rel_p}")
            if log_cb:
                log_cb(f"↑ Subiendo {rel_p}")
            abs_p = os.path.join(data_dir, rel_p.replace("/", os.sep))
            try:
                client.put_file(rel_p, abs_p)
                loc_meta = local_files[rel_p]
                entry = {
                    "sha256": loc_meta["sha256"],
                    "size": loc_meta["size"],
                    "mtime": loc_meta["mtime"],
                }
                merged_manifest_files[rel_p] = entry
                base_files[rel_p] = dict(entry)
                uploaded_cnt += 1
            except Exception as e:
                err = f"Error subiendo {rel_p}: {e}"
                errors.append(err)
                if log_cb:
                    log_cb(f"✗ {err}")

        # 2. Downloads
        if not cancelled:
            for rel_p in downloads:
                if cancel_check and cancel_check():
                    cancelled = True
                    break
                done += 1
                if progress_cb:
                    progress_cb(done, total_ops, f"Descargando: {rel_p}")
                if log_cb:
                    log_cb(f"↓ Descargando {rel_p}")
                abs_p = os.path.join(data_dir, rel_p.replace("/", os.sep))
                rem_meta = remote_files.get(rel_p, {})
                try:
                    client.download_file(rel_p, abs_p, remote_mtime=rem_meta.get("mtime"))
                    st = os.stat(abs_p)
                    sha = _compute_file_sha256(abs_p)
                    entry = {
                        "sha256": sha,
                        "size": st.st_size,
                        "mtime": float(st.st_mtime),
                    }
                    merged_manifest_files[rel_p] = entry
                    base_files[rel_p] = dict(entry)
                    downloaded_cnt += 1
                except Exception as e:
                    err = f"Error descargando {rel_p}: {e}"
                    errors.append(err)
                    if log_cb:
                        log_cb(f"✗ {err}")

        # 3. Delete remote
        if not cancelled:
            for rel_p in delete_remote:
                if cancel_check and cancel_check():
                    cancelled = True
                    break
                done += 1
                if progress_cb:
                    progress_cb(done, total_ops, f"Eliminando en servidor: {rel_p}")
                if log_cb:
                    log_cb(f"🗑 Eliminando en servidor {rel_p}")
                try:
                    client.delete(rel_p)
                    merged_manifest_files.pop(rel_p, None)
                    base_files.pop(rel_p, None)
                    del_remote_cnt += 1
                except Exception as e:
                    err = f"Error eliminando en servidor {rel_p}: {e}"
                    errors.append(err)
                    if log_cb:
                        log_cb(f"✗ {err}")

        # 4. Delete local
        if not cancelled:
            for rel_p in delete_local:
                if cancel_check and cancel_check():
                    cancelled = True
                    break
                done += 1
                if progress_cb:
                    progress_cb(done, total_ops, f"Eliminando local: {rel_p}")
                if log_cb:
                    log_cb(f"🗑 Eliminando local {rel_p}")
                abs_p = os.path.join(data_dir, rel_p.replace("/", os.sep))
                try:
                    if os.path.isfile(abs_p):
                        os.remove(abs_p)
                        self._prune_empty_parent_dirs(abs_p, data_dir)
                    merged_manifest_files.pop(rel_p, None)
                    base_files.pop(rel_p, None)
                    del_local_cnt += 1
                except Exception as e:
                    err = f"Error eliminando local {rel_p}: {e}"
                    errors.append(err)
                    if log_cb:
                        log_cb(f"✗ {err}")

        # Persist remote manifest and local sync baseline (even on partial/cancelled runs so completed work is tracked)
        try:
            if uploaded_cnt > 0 or del_remote_cnt > 0 or not plan["remote_meta"].get("used_manifest", False):
                manifest_meta = self._upload_manifest(client, merged_manifest_files, use_cfg)
                use_cfg.last_remote_updated_at = manifest_meta["updated_at"]
                use_cfg.last_remote_updated_by = manifest_meta["updated_by"]
            else:
                use_cfg.last_remote_updated_at = plan["remote_meta"].get("updated_at", "")
                use_cfg.last_remote_updated_by = plan["remote_meta"].get("updated_by", "")
        except Exception as e:
            errors.append(f"Error actualizando manifiesto remoto: {e}")

        self._save_sync_base(data_dir, use_cfg, base_files)

        summary_parts = []
        if uploaded_cnt:
            summary_parts.append(f"↑ {uploaded_cnt} subidos")
        if downloaded_cnt:
            summary_parts.append(f"↓ {downloaded_cnt} descargados")
        if del_remote_cnt:
            summary_parts.append(f"🗑 {del_remote_cnt} borrados en servidor")
        if del_local_cnt:
            summary_parts.append(f"🗑 {del_local_cnt} borrados localmente")
        if not summary_parts:
            summary_parts.append("Sin cambios aplicados")
        summary_str = " | ".join(summary_parts)

        now_local = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
        use_cfg.last_sync_at = now_local
        if cancelled:
            use_cfg.last_sync_status = "CANCELADO"
        elif errors:
            use_cfg.last_sync_status = "CON_ERRORES"
        else:
            use_cfg.last_sync_status = "OK"
        use_cfg.last_sync_summary = summary_str
        self.save_config(use_cfg)

        return {
            "success": (not errors and not cancelled),
            "cancelled": cancelled,
            "uploaded": uploaded_cnt,
            "downloaded": downloaded_cnt,
            "deleted_remote": del_remote_cnt,
            "deleted_local": del_local_cnt,
            "unchanged": plan["unchanged"],
            "conflicts": conflicts,
            "errors": errors,
            "local_changed": (downloaded_cnt > 0 or del_local_cnt > 0),
            "safety_backup_path": safety_backup_path,
            "summary": summary_str,
        }

    def _upload_manifest(
        self,
        client: OwnCloudWebDAVClient,
        files_map: Dict[str, Dict[str, Any]],
        cfg: SyncConfig,
    ) -> Dict[str, str]:
        now_iso = datetime.now(timezone.utc).isoformat()
        device = (cfg.device_name or socket.gethostname() or "Equipo").strip()
        manifest = {
            "schema_version": 1,
            "app": "ControlHVAC",
            "updated_at": now_iso,
            "updated_at_local": datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
            "updated_by": device,
            "files": files_map,
        }
        raw = json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8")
        client.put_bytes(SYNC_MANIFEST_FILENAME, raw, content_type="application/json; charset=utf-8")
        return {"updated_at": manifest["updated_at_local"], "updated_by": device}
