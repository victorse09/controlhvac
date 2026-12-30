"""
JSON Storage Engine for ControlHVAC CMMS.

Provides atomic read/write operations for JSON data files with:
- Atomic writes (write to temp file, then rename)
- Automatic directory creation
- Backup before write
- Index management for fast lookups
- Error handling and recovery
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime
from typing import Any, Optional


class JsonStorageEngine:
    """Atomic JSON file storage engine with backup support."""

    def __init__(self, base_dir: str):
        """Initialize the storage engine.

        Args:
            base_dir: Root directory for all data storage.
        """
        self._base_dir = base_dir
        self._ensure_directory(base_dir)

    @property
    def base_dir(self) -> str:
        """Return the base data directory."""
        return self._base_dir

    @property
    def base_path(self) -> str:
        """Alias for base_dir."""
        return self._base_dir

    def _ensure_directory(self, path: str) -> None:
        """Create directory and all parents if they don't exist."""
        os.makedirs(path, exist_ok=True)

    def _get_full_path(self, relative_path: str) -> str:
        """Convert a relative path to full path within base_dir."""
        return os.path.join(self._base_dir, relative_path)

    def save_document(self, collection: str, item_id: str, filename: str, data: dict | list) -> str:
        """Save a document in collection/item_id/filename."""
        rel_path = os.path.join(collection, item_id, filename)
        return self.save(rel_path, data)

    def load_document(self, collection: str, item_id: str, filename: str, default: Any = None) -> dict | list | None:
        """Load a document from collection/item_id/filename."""
        rel_path = os.path.join(collection, item_id, filename)
        return self.load(rel_path, default=default)

    def update_index(self, collection: str, item_id: str, summary: dict) -> None:
        """Update the index for a given collection."""
        index_path = os.path.join(collection, "index.json")
        self.save_to_index(index_path, item_id, summary)

    def get_index(self, collection: str) -> dict:
        """Get the index dictionary for a given collection."""
        index_path = os.path.join(collection, "index.json")
        return self.load_index(index_path)

    def save(self, relative_path: str, data: dict | list,
             backup: bool = True) -> str:
        """Save data to a JSON file atomically.

        Args:
            relative_path: Path relative to base_dir (e.g., 'clients/index.json').
            data: Dictionary or list to serialize.
            backup: Whether to create a backup of existing file.

        Returns:
            Full path to the saved file.

        Raises:
            IOError: If the write operation fails.
        """
        full_path = self._get_full_path(relative_path)
        directory = os.path.dirname(full_path)
        self._ensure_directory(directory)

        # Create backup of existing file
        if backup and os.path.exists(full_path):
            self._create_backup(full_path)

        # Atomic write: write to temp file, then rename
        try:
            fd, temp_path = tempfile.mkstemp(
                suffix='.tmp',
                dir=directory
            )
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2,
                          default=str)

            # On Windows, we need to remove target first
            if os.path.exists(full_path):
                os.replace(temp_path, full_path)
            else:
                os.rename(temp_path, full_path)

        except Exception as e:
            # Clean up temp file on failure
            if 'temp_path' in locals() and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
            raise IOError(
                f"Error al guardar archivo {relative_path}: {e}"
            ) from e

        return full_path

    def load(self, relative_path: str,
             default: Any = None) -> dict | list | None:
        """Load data from a JSON file.

        Args:
            relative_path: Path relative to base_dir.
            default: Default value if file doesn't exist.

        Returns:
            Parsed JSON data, or default value.
        """
        full_path = self._get_full_path(relative_path)

        if not os.path.exists(full_path) or os.path.isdir(full_path):
            return default

        try:
            with open(full_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            # Try to recover from backup
            backup_path = full_path + '.bak'
            if os.path.exists(backup_path):
                try:
                    with open(backup_path, 'r', encoding='utf-8') as f:
                        return json.load(f)
                except (json.JSONDecodeError, IOError):
                    pass
            print(f"[WARNING] Error al leer {relative_path}: {e}")
            return default
        except IOError as e:
            print(f"[WARNING] Error de E/S leyendo {relative_path}: {e}")
            return default

    def delete(self, relative_path: str,
               backup: bool = True) -> bool:
        """Delete a JSON file.

        Args:
            relative_path: Path relative to base_dir.
            backup: Whether to create a backup before deleting.

        Returns:
            True if file was deleted, False if it didn't exist.
        """
        full_path = self._get_full_path(relative_path)

        if not os.path.exists(full_path):
            return False

        if backup:
            self._create_backup(full_path)

        try:
            os.remove(full_path)
            return True
        except OSError as e:
            print(f"[WARNING] Error al eliminar {relative_path}: {e}")
            return False

    def delete_directory(self, relative_path: str,
                         backup: bool = True) -> bool:
        """Delete a directory and all its contents.

        Args:
            relative_path: Directory path relative to base_dir.
            backup: Whether to create backups of JSON files first.

        Returns:
            True if directory was deleted.
        """
        full_path = self._get_full_path(relative_path)

        if not os.path.exists(full_path):
            return False

        if backup:
            # Backup all JSON files in the directory
            for root, _dirs, files in os.walk(full_path):
                for filename in files:
                    if filename.endswith('.json'):
                        self._create_backup(os.path.join(root, filename))

        try:
            shutil.rmtree(full_path)
            return True
        except OSError as e:
            print(
                f"[WARNING] Error al eliminar directorio "
                f"{relative_path}: {e}"
            )
            return False

    def exists(self, relative_path: str) -> bool:
        """Check if a file exists."""
        return os.path.exists(self._get_full_path(relative_path))

    def list_files(self, relative_dir: str,
                   extension: str = '.json') -> list[str]:
        """List files in a directory.

        Args:
            relative_dir: Directory path relative to base_dir.
            extension: File extension to filter by.

        Returns:
            List of filenames matching the extension.
        """
        full_path = self._get_full_path(relative_dir)

        if not os.path.exists(full_path):
            return []

        return [
            f for f in os.listdir(full_path)
            if os.path.isfile(os.path.join(full_path, f))
            and f.endswith(extension)
        ]

    def list_directories(self, relative_dir: str) -> list[str]:
        """List subdirectories in a directory.

        Args:
            relative_dir: Directory path relative to base_dir.

        Returns:
            List of subdirectory names.
        """
        full_path = self._get_full_path(relative_dir)

        if not os.path.exists(full_path):
            return []

        return [
            d for d in os.listdir(full_path)
            if os.path.isdir(os.path.join(full_path, d))
        ]

    # ----- Index Management -----

    def _normalize_index_path(self, index_path_or_collection: str) -> str:
        if not index_path_or_collection.endswith('.json'):
            return os.path.join(index_path_or_collection, "index.json")
        return index_path_or_collection

    def save_to_index(self, index_path: str, item_id: str,
                      summary: dict) -> None:
        """Add or update an item in an index file.

        Args:
            index_path: Path to the index JSON file (e.g., 'clients/index.json').
            item_id: Unique identifier for the item.
            summary: Summary data to store in the index.
        """
        index_path = self._normalize_index_path(index_path)
        index = self.load(index_path, default={})
        if not isinstance(index, dict):
            index = {}
        index[item_id] = summary
        self.save(index_path, index, backup=False)

    def remove_from_index(self, index_path: str,
                          item_id: str) -> None:
        """Remove an item from an index file.

        Args:
            index_path: Path to the index JSON file.
            item_id: Unique identifier to remove.
        """
        index_path = self._normalize_index_path(index_path)
        index = self.load(index_path, default={})
        if isinstance(index, dict) and item_id in index:
            del index[item_id]
            self.save(index_path, index, backup=False)

    def load_index(self, index_path: str) -> dict:
        """Load an index file.

        Args:
            index_path: Path to the index JSON file.

        Returns:
            Dictionary with item_id -> summary mappings.
        """
        index_path = self._normalize_index_path(index_path)
        data = self.load(index_path, default={})
        if not isinstance(data, dict):
            return {}
        return data

    # ----- Backup Management -----

    def _create_backup(self, full_path: str) -> None:
        """Create a backup of a file with .bak extension."""
        backup_path = full_path + '.bak'
        try:
            shutil.copy2(full_path, backup_path)
        except OSError:
            pass  # Silently skip if backup fails

    def create_full_backup(self, backup_name: Optional[str] = None) -> str:
        """Create a full backup of all data.

        Args:
            backup_name: Custom name for the backup. If None, uses timestamp.

        Returns:
            Path to the backup directory.
        """
        if backup_name is None:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            backup_name = f"backup_{timestamp}"

        backup_dir = os.path.join(self._base_dir, 'backups', backup_name)
        self._ensure_directory(backup_dir)

        # Copy all data directories (excluding backups)
        for item in os.listdir(self._base_dir):
            if item == 'backups':
                continue
            src = os.path.join(self._base_dir, item)
            dst = os.path.join(backup_dir, item)
            try:
                if os.path.isdir(src):
                    shutil.copytree(src, dst, dirs_exist_ok=True)
                elif os.path.isfile(src):
                    shutil.copy2(src, dst)
            except OSError:
                pass

        return backup_dir

    # ----- Photo/Attachment Management -----

    def save_photo(self, photo_source: str, target_subdir: str,
                   filename: str, compress: bool = True,
                   max_size: int = 1920,
                   quality: int = 80) -> str:
        """Save a photo with optional compression.

        Args:
            photo_source: Source path of the photo file.
            target_subdir: Subdirectory within photos_dir (e.g., 'work_orders/WO-001').
            filename: Target filename.
            compress: Whether to compress the image.
            max_size: Maximum dimension (width or height) in pixels.
            quality: JPEG quality (1-100).

        Returns:
            Relative path to the saved photo.
        """
        photos_dir = os.path.join(self._base_dir, 'photos', target_subdir)
        self._ensure_directory(photos_dir)

        target_path = os.path.join(photos_dir, filename)

        if compress:
            try:
                from PIL import Image
                img = Image.open(photo_source)

                # Convert RGBA to RGB for JPEG
                if img.mode in ('RGBA', 'P'):
                    img = img.convert('RGB')

                # Resize if larger than max_size
                if max(img.size) > max_size:
                    img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)

                # Save with compression
                img.save(target_path, 'JPEG', quality=quality, optimize=True)

            except ImportError:
                # Pillow not available, copy as-is
                shutil.copy2(photo_source, target_path)
            except Exception as e:
                print(f"[WARNING] Error al comprimir imagen: {e}")
                shutil.copy2(photo_source, target_path)
        else:
            shutil.copy2(photo_source, target_path)

        return os.path.join('photos', target_subdir, filename)

    def save_attachment(self, source_path: str, target_subdir: str,
                        filename: str) -> str:
        """Save an attachment file.

        Args:
            source_path: Source file path.
            target_subdir: Subdirectory for attachments.
            filename: Target filename.

        Returns:
            Relative path to the saved attachment.
        """
        attach_dir = os.path.join(
            self._base_dir, 'attachments', target_subdir
        )
        self._ensure_directory(attach_dir)

        target_path = os.path.join(attach_dir, filename)
        shutil.copy2(source_path, target_path)

        return os.path.join('attachments', target_subdir, filename)

    def get_full_path(self, relative_path: str) -> str:
        """Get the full filesystem path for a relative path."""
        return self._get_full_path(relative_path)

    def initialize_structure(self) -> None:
        """Create the initial directory structure for data storage."""
        directories = [
            'clients',
            'equipment',
            'incidents',
            'work_orders',
            'maintenance_schedules',
            'inventory',
            'inventory/supplies',
            'inventory/epp',
            'inventory/gases',
            'inventory/gas_movements',
            'inventory/panol_movements',
            'technicians',
            'library',
            'library/files',
            'photos',
            'attachments',
            'backups',
        ]
        for d in directories:
            self._ensure_directory(self._get_full_path(d))

        # Create default index files if they don't exist
        default_indices = [
            'clients/index.json',
            'equipment/index.json',
            'incidents/index.json',
            'work_orders/index.json',
            'technicians/index.json',
            'library/index.json',
        ]
        for idx_path in default_indices:
            if not self.exists(idx_path):
                self.save(idx_path, {}, backup=False)

        # Create default inventory files if they don't exist
        if not self.exists('inventory/tools.json'):
            self.save('inventory/tools.json', [], backup=False)
        if not self.exists('inventory/spare_parts.json'):
            self.save('inventory/spare_parts.json', [], backup=False)
        if not self.exists('inventory/movements.json'):
            self.save('inventory/movements.json', [], backup=False)
        if not self.exists('maintenance_schedules/schedules.json'):
            self.save(
                'maintenance_schedules/schedules.json', [], backup=False
            )
        if not self.exists('library/documents.json'):
            self.save('library/documents.json', [], backup=False)

