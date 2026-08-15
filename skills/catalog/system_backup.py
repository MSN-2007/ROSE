"""
skills/catalog/system_backup.py — Workspace & Memory Backup Skill

Creates timestamped compressed zip archives of ROSE memory, configuration, and Obsidian notes.
"""

from datetime import datetime
from pathlib import Path
import zipfile

SKILL_META = {
    "name": "system_backup",
    "description": "Create timestamped zip backups of ROSE memory, obsidian notes, and configuration",
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["backup", "archive", "storage", "security", "memory"],
}

BASE_DIR = Path(__file__).resolve().parent.parent.parent
BACKUP_DIR = BASE_DIR / "backups"


def run(target: str = "memory") -> str:
    """
    Create a backup archive.

    Args:
        target: 'memory' | 'obsidian' | 'full'

    Returns:
        Backup summary with archive path and file count.
    """
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target_clean = target.lower().strip()

    archive_name = f"rose_backup_{target_clean}_{timestamp}.zip"
    archive_path = BACKUP_DIR / archive_name

    folders_to_backup = []
    if target_clean in ("memory", "all", "full"):
        folders_to_backup.append(BASE_DIR / "memory")
        folders_to_backup.append(BASE_DIR / "config")
    if target_clean in ("obsidian", "notes", "all", "full"):
        folders_to_backup.append(BASE_DIR / "obsidian_vault")

    if not folders_to_backup:
        return f"Unknown backup target '{target}'. Choose 'memory', 'obsidian', or 'full'."

    file_count = 0
    total_size = 0

    try:
        with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for folder in folders_to_backup:
                if folder.exists():
                    for file in folder.rglob("*"):
                        if file.is_file() and not file.name.endswith(".zip") and "__pycache__" not in str(file):
                            arcname = file.relative_to(BASE_DIR)
                            zf.write(file, arcname)
                            file_count += 1
                            total_size += file.stat().st_size

        compressed_size = archive_path.stat().st_size / 1024

        return (
            f"💾 **System Backup Complete**\n"
            f"• Target: `{target_clean}`\n"
            f"• Files Archived: {file_count}\n"
            f"• Archive Path: `{archive_path.name}`\n"
            f"• Archive Size: {compressed_size:.1f} KB\n"
            f"• Saved in: `{archive_path.parent}`"
        )
    except Exception as e:
        return f"Backup failed: {e}"
