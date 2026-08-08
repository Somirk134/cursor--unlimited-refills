
"""Cursor 认证信息管理 — 写入 state.vscdb 与 storage.json。"""
import json
import sqlite3
import os
import sys
def sqlite_value_to_str(value) -> str:
    """SQLite itemTable.value 在部分 Windows 环境为 bytes，须转为 str 再交给 Qt。"""
    if value is None:
        return ''
    else:
        if isinstance(value, bytes):
            return value.decode('utf-8', errors='replace')
        else:
            if isinstance(value, str):
                return value
            else:
                return str(value)
def _vscdb_path() -> str:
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
def _storage_json_path() -> str:
    return os.path.join(os.path.dirname(_vscdb_path()), 'storage.json')
def _write_storage_json_auth(
    email: str = '',
    access_token: str = '',
    refresh_token: str = '',
    *,
    clear_keys: tuple[str, ...] = (),
) -> None:
    """同步 auth 到 storage.json（部分 Cursor 版本/路径会读这里）。"""
    storage_path = _storage_json_path()
    data = {}
    if os.path.isfile(storage_path):
        try:
            with open(storage_path, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        except (json.JSONDecodeError, OSError):
            pass
    if email:
        data['cursor.email'] = email
        data['cursorAuth/cachedEmail'] = email
    if access_token:
        data['cursorAuth/accessToken'] = access_token
    if refresh_token:
        data['cursorAuth/refreshToken'] = refresh_token
    for key in clear_keys:
        data.pop(key, None)
    os.makedirs(os.path.dirname(storage_path), exist_ok=True)
    with open(storage_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
class CursorAuthManager:
    def __init__(self):
        self.db_path = _vscdb_path()
    def _read_key(self, key: str):
        conn = None
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            cur = conn.cursor()
            cur.execute('SELECT value FROM itemTable WHERE key = ?', (key,))
            row = cur.fetchone()
            return sqlite_value_to_str(row[0]) if row and row[0] is not None else None
        except Exception:
            return None
        else:
            if conn:
                conn.close()
        finally:
            pass
    def get_token(self) -> str:
        return sqlite_value_to_str(self._read_key('cursorAuth/accessToken'))
    def get_email(self) -> str:
        return sqlite_value_to_str(self._read_key('cursorAuth/cachedEmail'))
    def update_auth(
        self,
        email=None,
        access_token=None,
        refresh_token=None,
        *,
        clear_keys: tuple[str, ...] = (),
    ) -> bool:
        """更新 Cursor 本地认证信息（数据库与 storage.json）。"""
        updates = []
        updates.append(('cursorAuth/cachedSignUpType', 'Auth_0'))
        if email is not None:
            updates.append(('cursorAuth/cachedEmail', email))
        if access_token is not None:
            updates.append(('cursorAuth/accessToken', access_token))
        if refresh_token is not None:
            updates.append(('cursorAuth/refreshToken', refresh_token))
        if not updates:
            print('没有提供任何要更新的值')
            return False
        conn = None
        try:
            conn = sqlite3.connect(self.db_path, timeout=8)
            conn.execute('PRAGMA busy_timeout=8000')
            cursor = conn.cursor()
            for key, value in updates:
                check_query = 'SELECT COUNT(*) FROM itemTable WHERE key = ?'
                cursor.execute(check_query, (key,))
                if cursor.fetchone()[0] == 0:
                    insert_query = 'INSERT INTO itemTable (key, value) VALUES (?, ?)'
                    cursor.execute(insert_query, (key, value))
                else:
                    update_query = 'UPDATE itemTable SET value = ? WHERE key = ?'
                    cursor.execute(update_query, (value, key))
                if cursor.rowcount > 0:
                    print(f"成功更新 {key.split('/')[(-1)]}")
                else:
                    print(f"未找到 {key.split('/')[(-1)]} 或值未变化")
            for key in clear_keys:
                cursor.execute('DELETE FROM itemTable WHERE key = ?', (key,))
                if cursor.rowcount > 0:
                    print(f"已清理 {key.split('/')[(-1)]}")
            conn.commit()
            return True
        except sqlite3.Error as e:
            print('数据库错误:', str(e))
            return False
        except Exception as e:
            print('发生错误:', str(e))
            return False
        finally:
            if conn:
                conn.close()
    def update_auth_disk(self, email: str | None=None, access_token: str | None=None, refresh_token: str | None=None) -> bool:
        """写入 state.vscdb + storage.json（Cursor 运行中也可尝试，WAL 并发安全）。"""
        selected_agent = ''
        if self.db_exists():
            selected_agent = (
                sqlite_value_to_str(self._read_key('cursor/glass.selectedAgent')).strip()
                or sqlite_value_to_str(self._read_key('cursor.glass.selectedAgent')).strip()
            )
        clear_keys = [
            'cursor/glass.selectedAgent',
            'cursor.glass.selectedAgent',
            'workbench.experiments.statsigBootstrap',
            'cursorai/serverConfig',
        ]
        if selected_agent and selected_agent != 'empty-state-draft':
            clear_keys.extend([
                f'cursor/glass.editorPanelFullscreen/{selected_agent}',
                f'glass/cursor.editorPanelVisibility.agent/{selected_agent}',
            ])
        db_ok = False
        if self.db_exists():
            db_ok = self.update_auth(email, access_token, refresh_token, clear_keys=tuple(clear_keys))
        json_ok = False
        try:
            _write_storage_json_auth(
                email=email or '',
                access_token=access_token or '',
                refresh_token=refresh_token or access_token or '',
                clear_keys=tuple(clear_keys),
            )
            json_ok = True
        except OSError as e:
            print(f'[CursorAuth] storage.json 写入失败: {e}')
        return db_ok or json_ok
    def db_exists(self) -> bool:
        return os.path.exists(self.db_path)
