"""Cursor state.vscdb 备份/恢复 — 对接 core.cursor_db_backup。"""
from __future__ import annotations

from core.cursor_db_backup import (
    backup_all_conversations,
    delete_conversation_backup,
    human_size,
    import_conversation_backup,
    list_backups,
    vscdb_path,
)


def db_path_display() -> str:
    try:
        return vscdb_path()
    except Exception as e:
        return f"（无法定位: {e}）"


def list_backup_rows() -> list[dict]:
    rows = []
    for item in list_backups():
        rows.append({
            "filename": item.get("filename", ""),
            "created_at": str(item.get("created_at") or item.get("timestamp") or ""),
            "size_human": item.get("size_human") or human_size(int(item.get("size_bytes") or 0)),
            "cursor_version": item.get("cursor_version") or "—",
            "path": item.get("path", ""),
        })
    return rows


def run_backup() -> tuple[bool, str]:
    return backup_all_conversations()


def run_restore(filename: str | None = None) -> tuple[bool, str]:
    return import_conversation_backup(filename)


def run_delete(filename: str) -> tuple[bool, str]:
    return delete_conversation_backup(filename)
