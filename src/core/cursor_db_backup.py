
"""Cursor state.vscdb 备份 / 恢复 — 保留全部 Agent / Chat 对话历史。\n\n备份存放在 CursorChatBackupAI 目录（独立于本程序配置目录），仅本机、带时间戳。\n恢复时将备份覆盖回 Cursor 的 globalStorage/state.vscdb（需先退出 Cursor）。\n"""
from __future__ import annotations
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from typing import Any
MANIFEST_NAME = 'manifest.json'
_BACKUP_DIR_NAME = 'CursorChatBackupAI'
_MIGRATED_MARKER = '.migrated'
def _legacy_backup_roots() -> list[str]:
    """历史备份目录（按时间顺序尝试迁移）。"""
    home = os.path.expanduser('~')
    roots = [os.path.join(home, '.wuxian-assistant', 'cursor_db_backup')]
    if sys.platform == 'win32':
        appdata = os.getenv('APPDATA') or ''
        if appdata:
            roots.append(os.path.join(appdata, 'WuxianAssistant', 'CursorChatBackup'))
            roots.append(os.path.join(appdata, 'CursorChatBackup'))
    else:
        if sys.platform == 'darwin':
            roots.append(os.path.join(home, 'Library', 'Application Support', 'WuxianAssistant', 'CursorChatBackup'))
            roots.append(os.path.join(home, 'Library', 'Application Support', 'CursorChatBackup'))
        else:
            if sys.platform.startswith('linux'):
                roots.append(os.path.join(home, '.local', 'share', 'WuxianAssistant', 'CursorChatBackup'))
                roots.append(os.path.join(home, '.local', 'share', 'CursorChatBackup'))
    return roots
def _default_backup_root() -> str:
    if sys.platform == 'win32':
        appdata = os.getenv('APPDATA')
        if not appdata:
            raise EnvironmentError('APPDATA 环境变量未设置')
        else:
            return os.path.join(appdata, _BACKUP_DIR_NAME)
    else:
        if sys.platform == 'darwin':
            return os.path.abspath(os.path.expanduser(f'~/Library/Application Support/{_BACKUP_DIR_NAME}'))
        else:
            if sys.platform.startswith('linux'):
                return os.path.abspath(os.path.expanduser(f'~/.local/share/{_BACKUP_DIR_NAME}'))
            else:
                raise NotImplementedError(f'不支持的操作系统: {sys.platform}')
def _maybe_migrate_legacy_backups(dest: str) -> None:
    """一次性把历史备份目录迁到 CursorChatBackupAI。"""
    marker = os.path.join(dest, _MIGRATED_MARKER)
    if os.path.isfile(marker):
        return None
    else:
        try:
            for legacy in _legacy_backup_roots():
                if not os.path.isdir(legacy) or os.path.abspath(legacy) == os.path.abspath(dest):
                    continue
                for name in os.listdir(legacy):
                    if name.startswith('.'):
                        continue
                    src = os.path.join(legacy, name)
                    dst = os.path.join(dest, name)
                    if os.path.isfile(src) and (not os.path.exists(dst)):
                        try:
                            shutil.move(src, dst)
                        except OSError:
                            try:
                                shutil.copy2(src, dst)
                            except OSError:
                                pass
            with open(marker, 'w', encoding='utf-8') as f:
                f.write(datetime.now().isoformat(timespec='seconds'))
        except OSError:
            return None
def _backup_root() -> str:
    d = _default_backup_root()
    os.makedirs(d, exist_ok=True)
    _maybe_migrate_legacy_backups(d)
    return d
def vscdb_path() -> str:
    if sys.platform == 'win32':
        appdata = os.getenv('APPDATA')
        if not appdata:
            raise EnvironmentError('APPDATA 环境变量未设置')
        else:
            return os.path.join(appdata, 'Cursor', 'User', 'globalStorage', 'state.vscdb')
    else:
        if sys.platform == 'darwin':
            return os.path.abspath(os.path.expanduser('~/Library/Application Support/Cursor/User/globalStorage/state.vscdb'))
        else:
            if sys.platform.startswith('linux'):
                return os.path.abspath(os.path.expanduser('~/.config/Cursor/User/globalStorage/state.vscdb'))
            else:
                raise NotImplementedError(f'不支持的操作系统: {sys.platform}')
def _manifest_path() -> str:
    return os.path.join(_backup_root(), MANIFEST_NAME)
def _timestamp() -> str:
    return datetime.now().strftime('%Y%m%d_%H%M%S')
def human_size(num_bytes: int) -> str:
    n = float(num_bytes)
    for unit in ['B', 'KB', 'MB', 'GB']:
        if n < 1024 or unit == 'GB':
            if unit == 'B':
                return f'{int(n)} {unit}'
            else:
                return f'{n:.1f} {unit}'
        else:
            n /= 1024
    return f'{num_bytes} B'
def _load_manifest() -> list[dict[str, Any]]:
    path = _manifest_path()
    if not os.path.isfile(path):
        return []
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
    except Exception:
        pass
    return []
def _save_manifest(entries: list[dict[str, Any]]) -> None:
    with open(_manifest_path(), 'w', encoding='utf-8') as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
def _scan_backup_files() -> list[dict[str, Any]]:
    """扫描目录，与 manifest 合并（manifest 优先排序）。"""
    root = _backup_root()
    found = {}
    for name in os.listdir(root):
        if name.startswith('.') or not name.startswith('state.vscdb.') or (not name.endswith('.db')):
            continue
        else:
            path = os.path.join(root, name)
            if not os.path.isfile(path):
                continue
            else:
                ts = name[len('state.vscdb.'):-len('.db')]
                meta_path = os.path.join(root, f'state.vscdb.{ts}.meta.json')
                meta = {}
                if os.path.isfile(meta_path):
                    try:
                        with open(meta_path, 'r', encoding='utf-8') as f:
                            meta = json.load(f)
                    except Exception:
                        meta = {}
                st = os.stat(path)
                found[name] = {'filename': name, 'timestamp': ts, 'created_at': meta.get('created_at') or datetime.fromtimestamp(st.st_mtime).isoformat(timespec='seconds'), 'size_bytes': st.st_size, 'size_human': human_size(st.st_size), 'cursor_version': meta.get('cursor_version', ''), 'path': path}
    manifest = _load_manifest()
    ordered = []
    seen = set()
    for item in manifest:
        fn = item.get('filename')
        if isinstance(fn, str) and fn in found:
                ordered.append({**found[fn], **item})
                seen.add(fn)
    rest = [v for k, v in found.items() if k not in seen]
    rest.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
    ordered.extend(rest)
    ordered.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
    return ordered
def list_backups() -> list[dict[str, Any]]:
    return _scan_backup_files()
def latest_backup() -> dict[str, Any] | None:
    backups = list_backups()
    return backups[0] if backups else None
def _sqlite_backup(source: str, dest: str) -> None:
    """用 SQLite backup API 做一致性快照（Cursor 运行中也可尝试）。"""
    src_conn = sqlite3.connect(f'file:{source}?mode=ro', uri=True, timeout=60)
    dst_conn = sqlite3.connect(dest)
    try:
        with dst_conn:
            src_conn.backup(dst_conn)
    finally:
        src_conn.close()
        dst_conn.close()
def backup_all_conversations() -> tuple[bool, str]:
    """备份当前 Cursor 全部对话数据库到本机（带时间戳，不上传云端）。"""
    src = vscdb_path()
    if not os.path.isfile(src):
        return (False, '未找到 Cursor 数据库。\n请先安装 Cursor 并至少打开过一次。')
    else:
        ts = _timestamp()
        root = _backup_root()
        dest_name = f'state.vscdb.{ts}.db'
        dest_path = os.path.join(root, dest_name)
        meta_path = os.path.join(root, f'state.vscdb.{ts}.meta.json')
        try:
            _sqlite_backup(src, dest_path)
        except Exception as e:
            if os.path.exists(dest_path):
                try:
                    os.remove(dest_path)
                except OSError:
                    pass
            return (False, f'备份失败：{e}\n\n请先完全退出 Cursor 后重试。')
        size = os.path.getsize(dest_path)
        meta = {'filename': dest_name, 'created_at': datetime.now().isoformat(timespec='seconds'), 'timestamp': ts, 'size_bytes': size, 'size_human': human_size(size), 'source_path': src}
        try:
            from core import cursor_patch
            st = cursor_patch.collect_status()
            if st.found and st.install and st.install.version:
                        meta['cursor_version'] = st.install.version
        except Exception:
            pass
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        entries = [e for e in _load_manifest() if e.get('filename')!= dest_name]
        entries.insert(0, meta)
        _save_manifest(entries)
        return (True, '备份成功')
def import_conversation_backup(filename: str | None=None) -> tuple[bool, str]:
    """将备份导入 Cursor。filename 为空则使用最新一份。"""
    from core.cursor_process import _is_cursor_running
    if _is_cursor_running():
        return (False, '请先完全退出 Cursor，再点「导入历史对话」。')
    else:
        backups = list_backups()
        if not backups:
            return (False, '没有找到历史备份。\n请先点「备份全部对话」。')
        else:
            chosen = None
            if filename:
                for b in backups:
                    if b.get('filename') == filename:
                        chosen = b
                        break
                if not chosen:
                    return (False, f'备份不存在：{filename}')
            else:
                chosen = backups[0]
            src_path = chosen.get('path') or os.path.join(_backup_root(), chosen['filename'])
            if not os.path.isfile(src_path):
                return (False, f"备份文件丢失：{chosen.get('filename', '')}")
            else:
                dst = vscdb_path()
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if os.path.isfile(dst):
                    ts = _timestamp()
                    bak = f'{dst}.before_import.{ts}.bak'
                    try:
                        shutil.copy2(dst, bak)
                    except Exception as e:
                        return (False, f'无法备份当前数据库（导入前保护）：{e}')
                for suffix in ['-wal', '-shm']:
                    side = dst + suffix
                    if os.path.exists(side):
                        try:
                            os.remove(side)
                        except OSError as e:
                            return (False, f'无法清理 {os.path.basename(side)}：{e}。请确认 Cursor 已完全退出。')
                try:
                    shutil.copy2(src_path, dst)
                except Exception as e:
                    return (False, f'导入失败：{e}')
                return (True, '恢复成功')

def delete_conversation_backup(filename: str) -> tuple[bool, str]:
    """删除一份本机对话备份（含 .meta.json 与 manifest 记录）。"""
    name = str(filename or '').strip()
    if not name.startswith('state.vscdb.') or not name.endswith('.db'):
        return (False, f'无效备份文件名：{filename}')
    root = _backup_root()
    path = os.path.join(root, name)
    if not os.path.isfile(path):
        entries = [e for e in _load_manifest() if e.get('filename') != name]
        if len(entries) != len(_load_manifest()):
            _save_manifest(entries)
        return (False, f'备份文件不存在：{name}')
    ts = name[len('state.vscdb.'):-len('.db')]
    meta_path = os.path.join(root, f'state.vscdb.{ts}.meta.json')
    try:
        os.remove(path)
        if os.path.isfile(meta_path):
            os.remove(meta_path)
        entries = [e for e in _load_manifest() if e.get('filename') != name]
        _save_manifest(entries)
        return (True, f'已删除 {name}')
    except OSError as e:
        return (False, f'删除失败：{e}')