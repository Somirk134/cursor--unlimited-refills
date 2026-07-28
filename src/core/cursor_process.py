# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'core\\cursor_process.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Cursor 进程管理 — 退出、启动、清缓存、安装卸载（不依赖 psutil）"""
from __future__ import annotations
import errno
import glob as _glob
import json as _json
import os
import sys
import tempfile
import time
import shutil
import subprocess
import platform
import urllib.request
_STARTUP_NO_WINDOW: dict = {}
if sys.platform == 'win32':
    _si = subprocess.STARTUPINFO()
    _si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    _si.wShowWindow = 0
    _STARTUP_NO_WINDOW = {'startupinfo': _si, 'creationflags': 134217728}
def _run_quiet(args, timeout=120, **extra):
    """Run a subprocess, suppressing output and avoiding GBK decode errors on Windows."""
    kw = dict(_STARTUP_NO_WINDOW, **extra)
    kw['stdout'] = subprocess.DEVNULL
    kw['stderr'] = subprocess.DEVNULL
    return subprocess.run(args, timeout=timeout, **kw)
def _run_capture(args, timeout=60, **extra):
    """Run a subprocess and capture output safely (UTF-8 with replace on Windows)."""
    kw = dict(_STARTUP_NO_WINDOW, **extra)
    kw['capture_output'] = True
    if sys.platform == 'win32':
        kw['encoding'] = 'utf-8'
        kw['errors'] = 'replace'
    else:
        kw['text'] = True
    return subprocess.run(args, timeout=timeout, **kw)
def _cursor_data_root() -> str:
    if sys.platform == 'win32':
        appdata = os.getenv('APPDATA')
        if not appdata:
            raise EnvironmentError('APPDATA 环境变量未设置')
        else:
            return os.path.join(appdata, 'Cursor')
    else:
        if sys.platform == 'darwin':
            return os.path.abspath(os.path.expanduser('~/Library/Application Support/Cursor'))
        else:
            if sys.platform.startswith('linux'):
                return os.path.abspath(os.path.expanduser('~/.config/Cursor'))
            else:
                raise NotImplementedError(f'不支持的操作系统: {sys.platform}')
def clear_cursor_cache() -> bool:
    """删除 Cursor 数据目录下所有包含 \'Cache\' 的子目录。\n    Windows 上同时清除 %APPDATA% 和 %LOCALAPPDATA% 下的缓存。"""
    roots = []
    try:
        roots.append(_cursor_data_root())
    except Exception:
        pass
    if sys.platform == 'win32':
        local = os.getenv('LOCALAPPDATA')
        if local:
            p = os.path.join(local, 'Cursor')
            if os.path.isdir(p) and p not in roots:
                    roots.append(p)
    count = 0
    errors = 0
    for root in roots:
        if not os.path.exists(root):
            continue
        else:
            try:
                for item in os.listdir(root):
                    full = os.path.join(root, item)
                    if os.path.isdir(full) and 'Cache' in item:
                        try:
                            shutil.rmtree(full)
                            count += 1
                            print(f'[Cache] Deleted: {full}')
                        except Exception as e:
                            errors += 1
                            print(f'[Cache] Failed to delete {full}: {e}')
            except Exception as e:
                print(f'[Cache] Failed to list {root}: {e}')
    print(f'已清除 {count} 个 Cursor 缓存目录' + (f' ({errors} 个失败)' if errors else ''))
    return True
_TRIAL_STORAGE_DIRS = ('Local Storage', 'Session Storage', 'IndexedDB', 'Service Worker', 'blob_storage', 'Shared Dictionary', 'WebStorage', 'databases')
def clear_cursor_trial_storage() -> bool:
    """删除 Cursor 数据目录下的网页存储目录（Local/Session Storage、IndexedDB 等）。\n\n    ⚠ 仅在 **Cursor 已完全关闭** 时调用！这些是 LevelDB 目录，运行中删除会让\n    Electron 崩溃或被进程立刻重建（无效）。完整重启换号/重置路径里 Cursor 已被\n    exit_cursor() 关闭，是唯一安全时机。\n    """
    roots = []
    try:
        roots.append(_cursor_data_root())
    except Exception:
        pass
    if sys.platform == 'win32':
        local = os.getenv('LOCALAPPDATA')
        if local:
            p = os.path.join(local, 'Cursor')
            if os.path.isdir(p) and p not in roots:
                    roots.append(p)
    targets = {name.lower() for name in _TRIAL_STORAGE_DIRS}
    count = 0
    for root in roots:
        if not os.path.exists(root):
            continue
        else:
            try:
                for item in os.listdir(root):
                    if item.lower() not in targets:
                        continue
                    else:
                        full = os.path.join(root, item)
                        if not os.path.isdir(full):
                            continue
                        else:
                            try:
                                shutil.rmtree(full)
                                count += 1
                                print(f'[TrialStorage] Deleted: {full}')
                            except Exception as e:
                                print(f'[TrialStorage] Failed to delete {full}: {e}')
            except Exception as e:
                print(f'[TrialStorage] Failed to list {root}: {e}')
    print(f'已清除 {count} 个 Cursor 网页存储目录')
    return True
def disable_cursor_auto_update() -> bool:
    # irreducible cflow, using cdg fallback
    """禁用 Cursor 自动更新：在 User/settings.json 中设置 update.mode = none"""
    # ***<module>.disable_cursor_auto_update: Failure: Compilation Error
    import json as _json
    settings_path = os.path.join(_cursor_data_root(), 'User', 'settings.json')
    settings = {}
    try:
        if os.path.isfile(settings_path):
            with open(settings_path, 'r', encoding='utf-8') as f:
                settings = _json.load(f)
        if settings.get('update.mode') == 'none':
            return True
        settings['update.mode'] = 'none'
        os.makedirs(os.path.dirname(settings_path), exist_ok=True)
        with open(settings_path, 'w', encoding='utf-8') as f:
            _json.dump(settings, f, indent=4, ensure_ascii=False)
        return True
    except Exception:
        return False
def _is_cursor_running() -> bool:
    """检查 Cursor 是否在运行"""
    system = platform.system()
    try:
        if system == 'Darwin':
            r = subprocess.run(['pgrep', '-x', 'Cursor'], capture_output=True)
            return r.returncode == 0
        else:
            if system == 'Windows':
                r = _run_capture(['tasklist', '/FI', 'IMAGENAME eq Cursor.exe'], timeout=10)
                return 'Cursor.exe' in (r.stdout or '')
            else:
                r = subprocess.run(['pgrep', '-x', 'cursor'], capture_output=True)
                return r.returncode == 0
    except Exception:
        return False
def exit_cursor(timeout: int=5) -> bool:
    """关闭 Cursor，先温和退出，再强杀（含所有 Helper 子进程）"""
    system = platform.system()
    if not _is_cursor_running():
        print('未发现运行中的 Cursor 进程')
        return True
    else:
        print('开始退出 Cursor...')
        try:
            if system == 'Darwin':
                subprocess.run(['pkill', '-x', 'Cursor'], capture_output=True)
            else:
                if system == 'Windows':
                    for proc in ['Cursor.exe', 'cursor.exe']:
                        _run_quiet(['taskkill', '/F', '/IM', proc, '/T'], timeout=10)
                    for helper in ['Cursor Helper.exe', 'Cursor Helper (GPU).exe', 'Cursor Helper (Renderer).exe', 'Cursor Helper (Plugin).exe', 'Cursor Crash Reporter.exe', 'cursor_crashpad_handler.exe', 'CursorCrashpadHandler.exe', 'Update.exe']:
                        try:
                            _run_quiet(['taskkill', '/F', '/IM', helper, '/T'], timeout=5)
                        except Exception:
                            pass
                else:
                    subprocess.run(['pkill', '-x', 'cursor'], capture_output=True)
        except Exception as e:
            print(f'发送终止信号失败: {e}')
        start = time.time()
        while time.time() - start < timeout:
            if not _is_cursor_running():
                print('所有 Cursor 进程已正常关闭')
                time.sleep(2.0 if system == 'Windows' else 0.8)
                return True
            time.sleep(0.5)
        print('Cursor 进程仍在运行，追加强杀...')
        denied = False
        try:
            if system == 'Darwin':
                subprocess.run(['pkill', '-9', '-x', 'Cursor'], capture_output=True)
                subprocess.run(['pkill', '-9', '-f', 'Cursor Helper'], capture_output=True)
            else:
                if system == 'Windows':
                    for proc in ['Cursor.exe', 'cursor.exe', 'Cursor Helper.exe', 'Cursor Helper (GPU).exe', 'Cursor Helper (Renderer).exe', 'Cursor Helper (Plugin).exe', 'Cursor Crash Reporter.exe', 'cursor_crashpad_handler.exe', 'CursorCrashpadHandler.exe', 'Update.exe']:
                        try:
                            r = _run_capture(['taskkill', '/F', '/IM', proc, '/T'], timeout=8)
                            out = ((r.stdout or '') + (r.stderr or '')).lower()
                            if 'denied' in out or '拒绝' in out:
                                denied = True
                        except Exception:
                            continue
                else:
                    subprocess.run(['pkill', '-9', '-x', 'cursor'], capture_output=True)
        except Exception as e:
            print(f'强制结束失败: {e}')
        time.sleep(2.5 if system == 'Windows' else 1.5)
        if _is_cursor_running():
            if denied:
                print('仍有 Cursor 进程未能关闭：taskkill 被拒绝访问（Cursor 可能以管理员身份运行）')
            else:
                print('仍有 Cursor 进程未能关闭')
            return False
        else:
            print('所有 Cursor 进程已强制关闭')
            return True
_WORKBENCH_REL = os.path.join('app', 'out', 'vs', 'workbench', 'workbench.desktop.main.js')
def _has_workbench(resources_dir: str) -> bool:
    return os.path.isfile(os.path.join(resources_dir, _WORKBENCH_REL))
def _user_override_file() -> str:
    try:
        from api.client import CONFIG_DIR
    except Exception:
        CONFIG_DIR = os.path.join(os.path.expanduser('~'), '.wuxian-assistant')
    return os.path.join(CONFIG_DIR, 'cursor_install_override.json')
def load_user_cursor_path() -> str | None:
    # irreducible cflow, using cdg fallback
    """读取用户手动指定的 Cursor 安装根目录，无效则返回 None。"""
    # ***<module>.load_user_cursor_path: Failure: Compilation Error
    path = _user_override_file()
    if not os.path.isfile(path):
        return None
    try:
        import json as _json
        with open(path, 'r', encoding='utf-8') as f:
            data = _json.load(f) or {}
        root = (data.get('install_root') or '').strip()
        if root and os.path.isdir(root):
            return root
    except Exception:
        pass
    return None
def save_user_cursor_path(install_root: str) -> bool:
    """保存用户手动选择的 Cursor 安装根目录。"""
    try:
        import json as _json
        path = _user_override_file()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            _json.dump({'install_root': install_root}, f, ensure_ascii=False, indent=2)
    except Exception:
        return False
    else:
        return True
def clear_user_cursor_path() -> None:
    # irreducible cflow, using cdg fallback
    # ***<module>.clear_user_cursor_path: Failure: Compilation Error
    path = _user_override_file()
    try:
        if os.path.isfile(path):
            os.remove(path)
    except Exception:
        return None
def _resolve_user_root_to_executable(install_root: str) -> str | None:
    """把用户选择的目录解析为可执行文件。\n    支持：/path/to/Cursor.app（mac），%LOCALAPPDATA%\\Programs\\cursor（win），\n    或任意包含 Cursor.exe 的目录、或 app-x.y.z 的父目录。"""
    if not install_root or not os.path.isdir(install_root):
        return None
    else:
        system = platform.system()
        if system == 'Darwin':
            if install_root.endswith('.app'):
                exe = os.path.join(install_root, 'Contents', 'MacOS', 'Cursor')
                return exe if os.path.isfile(exe) else None
            else:
                nested = os.path.join(install_root, 'Cursor.app', 'Contents', 'MacOS', 'Cursor')
                return nested if os.path.isfile(nested) else None
        else:
            if system == 'Windows':
                for name in ['Cursor.exe', 'cursor.exe']:
                    p = os.path.join(install_root, name)
                    if os.path.isfile(p):
                        return p
                try:
                    app_dirs = sorted((it for it in os.listdir(install_root) if it.lower().startswith('app-') and os.path.isdir(os.path.join(install_root, it))), reverse=True)
                except OSError:
                    app_dirs = []
                for it in app_dirs:
                    for name in ['Cursor.exe', 'cursor.exe']:
                        p = os.path.join(install_root, it, name)
                        if os.path.isfile(p):
                            return p
            else:
                for name in ['cursor', 'Cursor']:
                    p = os.path.join(install_root, name)
                    if os.path.isfile(p):
                        return p
def _resolve_user_root_to_resources(install_root: str) -> str | None:
    """把用户选择的目录解析为 resources/ 子目录（包含 workbench JS 的那一层）。"""
    if not install_root or not os.path.isdir(install_root):
        return None
    else:
        system = platform.system()
        if system == 'Darwin':
            candidate = os.path.join(install_root, 'Contents', 'Resources')
            if _has_workbench(candidate):
                return candidate
            else:
                nested = os.path.join(install_root, 'Cursor.app', 'Contents', 'Resources')
                if _has_workbench(nested):
                    return nested
                else:
                    return None
        else:
            candidate = os.path.join(install_root, 'resources')
            if _has_workbench(candidate):
                return candidate
            else:
                try:
                    app_dirs = sorted((it for it in os.listdir(install_root) if it.lower().startswith('app-') and os.path.isdir(os.path.join(install_root, it))), reverse=True)
                except OSError:
                    app_dirs = []
                for it in app_dirs:
                    candidate2 = os.path.join(install_root, it, 'resources')
                    if _has_workbench(candidate2):
                        return candidate2
def validate_user_cursor_path(install_root: str) -> bool:
    """校验用户选择的目录确实是 Cursor 安装位置（含 workbench JS）。"""
    return _resolve_user_root_to_resources(install_root) is not None
def _windows_cursor_root() -> str | None:
    """Windows 标准安装根目录：%LOCALAPPDATA%\\Programs\\cursor"""
    appdata = os.getenv('LOCALAPPDATA') or ''
    if not appdata:
        userprofile = os.getenv('USERPROFILE') or ''
        if not userprofile:
            return None
        else:
            appdata = os.path.join(userprofile, 'AppData', 'Local')
    root = os.path.join(appdata, 'Programs', 'cursor')
    return root if os.path.isdir(root) else None
def _find_cursor_executable() -> str | None:
    """跨平台查找 Cursor 可执行文件 —— 严格模式，只认标准安装路径。\n    若用户在 UI 里手动指定过路径（点击「检测」按钮），优先使用该路径。"""
    override = load_user_cursor_path()
    if override:
        exe = _resolve_user_root_to_executable(override)
        if exe:
            return exe
    system = platform.system()
    if system == 'Darwin':
        p = '/Applications/Cursor.app/Contents/MacOS/Cursor'
        return p if os.path.isfile(p) else None
    else:
        if system == 'Windows':
            root = _windows_cursor_root()
            if not root:
                return None
            else:
                for name in ['Cursor.exe', 'cursor.exe']:
                    p = os.path.join(root, name)
                    if os.path.isfile(p):
                        return p
        else:
            for p in ['/usr/bin/cursor', '/usr/local/bin/cursor', os.path.expanduser('~/.local/bin/cursor')]:
                if os.path.isfile(p):
                    return p
def _cursor_install_root() -> str | None:
    """返回包含 workbench JS 的 resources 目录 —— 严格模式。\n    若用户手动指定过路径（点击「检测」按钮），优先使用该路径。"""
    override = load_user_cursor_path()
    if override:
        res = _resolve_user_root_to_resources(override)
        if res:
            return res
    system = platform.system()
    if system == 'Darwin':
        p = '/Applications/Cursor.app/Contents/Resources'
        return p if _has_workbench(p) else None
    else:
        if system == 'Windows':
            root = _windows_cursor_root()
            if not root:
                return None
            else:
                direct = os.path.join(root, 'resources')
                if _has_workbench(direct):
                    return direct
                else:
                    try:
                        app_dirs = sorted((item for item in os.listdir(root) if item.lower().startswith('app-') and os.path.isdir(os.path.join(root, item))), reverse=True)
                    except OSError:
                        app_dirs = []
                    for item in app_dirs:
                        candidate = os.path.join(root, item, 'resources')
                        if _has_workbench(candidate):
                            return candidate
        else:
            for prefix in ['/usr', '/usr/local', os.path.expanduser('~/.local')]:
                for sub in ['share', 'lib']:
                    candidate = os.path.join(prefix, sub, 'cursor', 'resources')
                    if _has_workbench(candidate):
                        return candidate
def _popen_detached_gui(argv: list) -> subprocess.Popen:
    """启动 GUI 程序并尽量与当前 Python/调试器进程树脱钩，避免关 IDE 时子进程被一并结束。"""
    system = platform.system()
    devnull = {'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL}
    if system == 'Windows':
        CREATE_NEW_PROCESS_GROUP = 512
        DETACHED_PROCESS = 8
        CREATE_BREAKAWAY_FROM_JOB = 16777216
        flags_try = (DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB, DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)
        for fl in flags_try:
            try:
                return subprocess.Popen(argv, creationflags=fl, close_fds=True, **devnull)
            except OSError:
                pass
        return subprocess.Popen(argv, **devnull)
    else:
        return subprocess.Popen(argv, start_new_session=True, close_fds=True, **devnull)
def open_cursor(after_inject: bool=False) -> bool:
    # irreducible cflow, using cdg fallback
    """启动 Cursor（不与助手进程绑在同一调试/进程组下，便于从 IDE 停止运行时不误关 Cursor）\n\n    after_inject: 注入后首次启动时传 True，会附加 --no-cached-data --disable-gpu\n                  参数来绕过 V8 字节码缓存（Windows 上修改 JS 后缓存不失效会导致黑屏）。\n    """
    # ***<module>.open_cursor: Failure: Compilation Error
    extra_args = []
    if after_inject:
        extra_args = ['--no-cached-data', '--disable-gpu']
        print(f'[open_cursor] post-inject launch with: {extra_args}')
    system = platform.system()
    try:
        if system == 'Darwin':
            if extra_args:
                exe = _find_cursor_executable()
                if exe:
                    _popen_detached_gui([exe] + extra_args)
                    print(f'Cursor 已启动 (post-inject): {exe}')
                    return True
            r = subprocess.run(['open', '-n', '-a', 'Cursor'], capture_output=True, timeout=30)
            if r.returncode == 0:
                print('Cursor 已启动 (open -a)')
                return True
            else:
                exe = _find_cursor_executable()
                if not exe:
                    print('未找到 Cursor 安装路径')
                    return False
                else:
                    _popen_detached_gui([exe] + extra_args)
                    print(f'Cursor 已启动: {exe}')
                    return True
        exe = _find_cursor_executable()
        if not exe:
            print('未找到 Cursor 安装路径')
            return False
        else:
            _popen_detached_gui([exe] + extra_args)
            print(f'Cursor 已启动: {exe}')
            return True
    except OSError as e:
        if e.errno == errno.EPIPE:
            print('Error: Broken pipe (EPIPE)')
        else:
            print(f'启动 Cursor 失败: {e}')
        return False
    except Exception as e:
        print(f'启动 Cursor 失败: {e}')
        return False
_FALLBACK_URLS = {'darwin_arm64': 'https://downloader.cursor.sh/arm64', 'darwin_x64': 'https://downloader.cursor.sh/darwin/x64', 'win32_x64': 'https://downloader.cursor.sh/windows', 'linux_x64': 'https://downloader.cursor.sh/linux'}
_CURSOR_API_PLATFORMS = {'darwin_arm64': 'darwin-arm64', 'darwin_x64': 'darwin-x64', 'win32_x64': 'win32-x64-user', 'linux_x64': 'linux-x64'}
_backend_download_urls: dict[str, str] = {}
def set_cursor_download_urls(urls: dict[str, str]):
    """Called by the UI layer to inject backend-configured download URLs."""
    _backend_download_urls.clear()
    _backend_download_urls.update(urls)
def _download_key() -> str:
    system = platform.system()
    if system == 'Darwin':
        arch = platform.machine().lower()
        return 'darwin_arm64' if 'arm' in arch else 'darwin_x64'
    else:
        if system == 'Windows':
            return 'win32_x64'
        else:
            return 'linux_x64'
def _resolve_download_url(key: str) -> str | None:
    # irreducible cflow, using cdg fallback
    """Resolve download URL: backend config -> Cursor official API -> fallback."""
    # ***<module>._resolve_download_url: Failure: Compilation Error
    if key in _backend_download_urls and _backend_download_urls[key]:
        print(f'[Download] Using backend-configured URL for {key}')
        return _backend_download_urls[key]
    api_platform = _CURSOR_API_PLATFORMS.get(key)
    if api_platform:
        api_url = f'https://www.cursor.com/api/download?platform={api_platform}&releaseTrack=stable'
        import json
        try:
            import requests as _req
            resp = _req.get(api_url, timeout=10, headers={'User-Agent': 'Mozilla/5.0'})
            resp.raise_for_status()
            data = resp.json()
            url = data.get('downloadUrl')
            if url:
                print(f"[Download] Using Cursor official URL for {key}: v{data.get('version', '?')}")
                return url
        except Exception:
            pass
        try:
            req = urllib.request.Request(api_url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                url = data.get('downloadUrl')
                if url:
                    print(f"[Download] Using Cursor official URL for {key}: v{data.get('version', '?')}")
                    return url
        except Exception as e:
            print(f'[Download] Cursor official API failed for {key}: {e}')
    return _FALLBACK_URLS.get(key)
def is_cursor_installed() -> bool:
    return _find_cursor_executable() is not None
def get_cursor_version() -> str | None:
    # irreducible cflow, using cdg fallback
    """Attempt to detect the installed Cursor version."""
    # ***<module>.get_cursor_version: Failure: Compilation Error
    system = platform.system()
    try:
        if system == 'Darwin':
            plist = '/Applications/Cursor.app/Contents/Info.plist'
            if os.path.isfile(plist):
                r = subprocess.run(['defaults', 'read', plist, 'CFBundleShortVersionString'], capture_output=True, text=True, timeout=5)
                if r.returncode == 0 and r.stdout.strip():
                    return r.stdout.strip()
            alt = os.path.expanduser('~/Applications/Cursor.app/Contents/Info.plist')
            if os.path.isfile(alt):
                r = subprocess.run(['defaults', 'read', alt, 'CFBundleShortVersionString'], capture_output=True, text=True, timeout=5)
                if r.returncode == 0 and r.stdout.strip():
                    return r.stdout.strip()
        if system == 'Windows':
            exe = _find_cursor_executable()
            if exe:
                pkg = os.path.join(os.path.dirname(exe), 'resources', 'app', 'package.json')
                if os.path.isfile(pkg):
                    with open(pkg, 'r', encoding='utf-8') as f:
                        return _json.load(f).get('version')
    except Exception:
        pass
    return None
def install_cursor(progress_cb=None) -> tuple[bool, str]:
    """Download and install Cursor. Returns (success, message).\n    progress_cb(percent, status_text) is called periodically if provided.\n    """
    system = platform.system()
    key = _download_key()
    url = _resolve_download_url(key)
    if not url:
        return (False, f'不支持当前系统架构: {key}')
    else:
        if progress_cb:
            progress_cb(0, '正在下载 Cursor...')
        try:
            if system == 'Darwin':
                return _install_macos(url, progress_cb)
            else:
                if system == 'Windows':
                    return _install_windows(url, progress_cb)
                else:
                    return _install_linux(url, progress_cb)
        except Exception as e:
            return (False, f'安装失败: {e}')
def _download_file(url: str, dest: str, progress_cb=None) -> bool:
    """Download a URL to dest, following redirects. Returns True on success."""
    # ***<module>._download_file: Failure: Different control flow
    try:
        import requests as _req
        resp = _req.get(url, stream=True, timeout=300, headers={'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'})
        resp.raise_for_status()
        total = int(resp.headers.get('Content-Length', 0))
        downloaded = 0
        chunk_size = 262144
        with open(dest, 'wb') as f:
            for chunk in resp.iter_content(chunk_size=chunk_size):
                if not chunk:
                    continue
                else:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb and total > 0:
                            pct = min(int(downloaded * 80 / total), 80)
                            mb = downloaded / 1048576
                            total_mb = total / 1048576
                            progress_cb(pct, f'下载中... {mb:.0f}/{total_mb:.0f} MB')
    except Exception as e:
        print(f'[Download] requests failed ({e}), falling back to urllib...')
    else:
        return True
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=300) as resp:
            total = int(resp.headers.get('Content-Length', 0))
            downloaded = 0
            chunk_size = 262144
            with open(dest, 'wb') as f:
                while True:
                    chunk = resp.read(chunk_size)
                    if not chunk:
                        pass
                    else:
                        f.write(chunk)
                        downloaded += len(chunk)
                        if progress_cb and total > 0:
                                pct = min(int(downloaded * 80 / total), 80)
                                mb = downloaded / 1048576
                                total_mb = total / 1048576
                                progress_cb(pct, f'下载中... {mb:.0f}/{total_mb:.0f} MB')
    except Exception as e:
        print(f'[Download] urllib also failed: {e}')
        return False
    else:
        return True
def _install_macos(url: str, progress_cb) -> tuple[bool, str]:
    # irreducible cflow, using cdg fallback
    # ***<module>._install_macos: Failure: Compilation Error
    tmpdir = tempfile.mkdtemp(prefix='cursor_install_')
    dmg_path = os.path.join(tmpdir, 'Cursor.dmg')
    try:
        if not _download_file(url, dmg_path, progress_cb):
            return (False, '下载 Cursor 安装包失败。\n\n可能原因：\n• 网络代理/VPN 阻止了下载地址\n• 网络连接不稳定\n\n解决方案：\n1. 尝试关闭/切换代理后重试\n2. 或手动访问 https://cursor.sh 下载安装')
        if progress_cb:
            progress_cb(82, '正在挂载安装包...')
        r = subprocess.run(['hdiutil', 'attach', dmg_path, '-nobrowse', '-quiet'], capture_output=True, text=True, timeout=60)
        if r.returncode!= 0:
            return (False, f'挂载 DMG 失败: {r.stderr.strip()}')
        mount_point = None
        for line in r.stdout.strip().splitlines():
            parts = line.split('\t')
            if len(parts) >= 3:
                mount_point = parts[-1].strip()
        if not mount_point:
            list_r = subprocess.run(['hdiutil', 'info'], capture_output=True, text=True, timeout=10)
            for line in (list_r.stdout or '').splitlines():
                if 'Cursor' in line and '/Volumes/' in line:
                    idx = line.find('/Volumes/')
                    if idx >= 0:
                        mount_point = line[idx:].strip()
                        break
        if not mount_point or not os.path.isdir(mount_point):
            mount_candidates = _glob.glob('/Volumes/Cursor*')
            if mount_candidates:
                mount_point = mount_candidates[0]
        if not mount_point or not os.path.isdir(mount_point):
            return (False, '无法找到 DMG 挂载点')
        app_src = os.path.join(mount_point, 'Cursor.app')
        if not os.path.isdir(app_src):
            for item in os.listdir(mount_point):
                if item.endswith('.app') and 'cursor' in item.lower():
                    app_src = os.path.join(mount_point, item)
                    break
        if not os.path.isdir(app_src):
            subprocess.run(['hdiutil', 'detach', mount_point, '-quiet'], timeout=30)
            return (False, f'DMG 中未找到 Cursor.app: {os.listdir(mount_point)}')
        if progress_cb:
            progress_cb(88, '正在安装到 Applications...')
        dest = '/Applications/Cursor.app'
        if os.path.exists(dest):
            shutil.rmtree(dest)
        subprocess.run(['cp', '-R', app_src, dest], capture_output=True, timeout=120)
        if progress_cb:
            progress_cb(96, '正在清理...')
        subprocess.run(['hdiutil', 'detach', mount_point, '-quiet'], capture_output=True, timeout=30)
        if not os.path.isdir(dest):
            return (False, '复制 Cursor.app 到 /Applications 失败')
        subprocess.run(['xattr', '-cr', dest], capture_output=True, timeout=30)
        if progress_cb:
            progress_cb(100, '安装完成')
        return (True, 'Cursor 已成功安装到 /Applications')
    finally:
        try:
            shutil.rmtree(tmpdir, ignore_errors=True)
        except Exception:
            pass
def _install_windows(url: str, progress_cb) -> tuple[bool, str]:
    # irreducible cflow, using cdg fallback
    # ***<module>._install_windows: Failure: Compilation Error
    tmpdir = tempfile.mkdtemp(prefix='cursor_install_')
    exe_path = os.path.join(tmpdir, 'CursorSetup.exe')
    try:
        if not _download_file(url, exe_path, progress_cb):
            return (False, '下载 Cursor 安装包失败。\n\n可能原因：\n• 网络代理/VPN 阻止了下载地址\n• 网络连接不稳定\n\n解决方案：\n1. 尝试关闭/切换代理后重试\n2. 或手动访问 https://cursor.sh 下载安装')
        if progress_cb:
            progress_cb(85, '正在运行安装程序...')
        r = _run_quiet([exe_path, '/S'], timeout=300)
        if progress_cb:
            progress_cb(100, '安装完成')
        if r.returncode == 0:
            return (True, 'Cursor 已成功安装')
        return (False, f'安装程序异常退出 (code={r.returncode})')
    finally:
        try:
            shutil.rmtree(tmpdir, ignore_errors=True)
        except Exception:
            pass
def _install_linux(url: str, progress_cb) -> tuple[bool, str]:
    # irreducible cflow, using cdg fallback
    # ***<module>._install_linux: Failure: Compilation Error
    tmpdir = tempfile.mkdtemp(prefix='cursor_install_')
    appimage_path = os.path.join(tmpdir, 'Cursor.AppImage')
    try:
        if not _download_file(url, appimage_path, progress_cb):
            return (False, '下载 Cursor 安装包失败。\n\n可能原因：\n• 网络代理/VPN 阻止了下载地址\n• 网络连接不稳定\n\n解决方案：\n1. 尝试关闭/切换代理后重试\n2. 或手动访问 https://cursor.sh 下载安装')
        if progress_cb:
            progress_cb(85, '正在安装...')
        dest = os.path.expanduser('~/.local/bin/cursor')
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(appimage_path, dest)
        os.chmod(dest, 493)
        if progress_cb:
            progress_cb(100, '安装完成')
        return (True, f'Cursor 已安装到 {dest}')
    finally:
        try:
            shutil.rmtree(tmpdir, ignore_errors=True)
        except Exception:
            pass
def uninstall_cursor(clean_data: bool=False) -> tuple[bool, str]:
    """Uninstall Cursor. If clean_data=True, also remove user data."""
    system = platform.system()
    try:
        exit_cursor(timeout=8)
        time.sleep(1)
        if system == 'Darwin':
            return _uninstall_macos(clean_data)
        else:
            if system == 'Windows':
                return _uninstall_windows(clean_data)
            else:
                return _uninstall_linux(clean_data)
    except Exception as e:
        return (False, f'卸载失败: {e}')
def _macos_sudo_remove(paths: list) -> tuple[bool, str]:
    # irreducible cflow, using cdg fallback
    """用 osascript ``with administrator privileges`` 一次性 sudo rm -rf 多个路径。\n\n    macOS 上 ``/Applications/`` 下的 app 通常 root 拥有，普通用户 shutil.rmtree\n    会撞 [Errno 13]。通过 AppleScript 弹原生密码框（支持 Touch ID），用户输完\n    密码后以 root 跑 rm -rf——比让用户自己开终端体验好。\n\n    返回 (success, detail)。detail 仅在失败时有意义，用于日志记录。\n    """
    # ***<module>._macos_sudo_remove: Failure: Compilation Error
    import shlex as _shlex
    if not paths:
        return (True, '')
    else:
        paths_quoted = ' '.join((_shlex.quote(p) for p in paths))
        inner_cmd = f'rm -rf {paths_quoted}'
        inner_for_apple = inner_cmd.replace('\\', '\\\\').replace('\"', '\\\"')
        applescript = f'do shell script \"{inner_for_apple}\" with administrator privileges'
    try:
        r = subprocess.run(['osascript', '-e', applescript], capture_output=True, text=True, timeout=300)
    except FileNotFoundError:
        return (False, '未找到 osascript')
    except subprocess.TimeoutExpired:
        return (False, '授权超时')
    except Exception as e:
        return (False, str(e))
    if r.returncode == 0:
        return (True, '')
    stderr = (r.stderr or '').strip()
    if '-128' in stderr or 'User canceled' in stderr:
        return (False, '用户取消了管理员授权')
    return (False, stderr or f'osascript 返回 {r.returncode}')
def _uninstall_macos(clean_data: bool) -> tuple[bool, str]:
    removed = []
    home = os.path.expanduser('~')
    for pattern in ['Cursor', 'Cursor Helper', 'Cursor Helper (GPU)', 'Cursor Helper (Renderer)', 'Cursor Helper (Plugin)']:
        try:
            subprocess.run(['pkill', '-9', '-f', pattern], capture_output=True, timeout=5)
        except Exception:
            pass
    time.sleep(1)
    sudo_paths = []
    if os.path.exists('/Applications/Cursor.app'):
        sudo_paths.append('/Applications/Cursor.app')
    for cli_path in ['/usr/local/bin/cursor']:
        if os.path.exists(cli_path) or os.path.islink(cli_path):
            sudo_paths.append(cli_path)
    if sudo_paths:
        ok, detail = _macos_sudo_remove(sudo_paths)
        if ok:
            removed.extend(sudo_paths)
        else:
            print(f'[Uninstall] 系统目录 sudo 删除失败: {detail}')
            for p in sudo_paths:
                if not os.path.exists(p) and (not os.path.islink(p)):
                        removed.append(p)
    user_app = os.path.expanduser('~/Applications/Cursor.app')
    if os.path.exists(user_app):
        try:
            shutil.rmtree(user_app)
            removed.append(user_app)
        except Exception as e:
            print(f'[Uninstall] rmtree {user_app} 失败: {e}')
    for cli_path in [os.path.expanduser('~/.local/bin/cursor')]:
        try:
            if os.path.exists(cli_path) or os.path.islink(cli_path):
                os.remove(cli_path)
                removed.append(cli_path)
        except Exception:
            continue
    data_dirs = [os.path.join(home, 'Library/Application Support/Cursor'), os.path.join(home, 'Library/Application Support/Caches/cursor-updater'), os.path.join(home, 'Library/Caches/Cursor'), os.path.join(home, 'Library/Caches/com.cursor.Cursor'), os.path.join(home, 'Library/Caches/com.cursor.Cursor.ShipIt'), os.path.join(home, 'Library/HTTPStorages/com.cursor.Cursor'), os.path.join(home, 'Library/Logs/Cursor'), os.path.join(home, 'Library/Preferences/com.cursor.Cursor.plist'), os.path.join(home, 'Library/Saved Application State/com.cursor.Cursor.savedState'), os.path.join(home, '.cursor'), os.path.join(home, '.cursor-server')]
    for pattern in _glob.glob(os.path.join(home, 'Library/Preferences/com.cursor*')):
        if pattern not in data_dirs:
            data_dirs.append(pattern)
    for pattern in _glob.glob(os.path.join(home, 'Library/Preferences/com.todesktop.*cursor*')):
        if pattern not in data_dirs:
            data_dirs.append(pattern)
    for pattern in _glob.glob(os.path.join(home, '.cursor*')):
        if pattern not in data_dirs:
            data_dirs.append(pattern)
    for d in data_dirs:
        try:
            if os.path.islink(d):
                os.remove(d)
                removed.append(d)
            else:
                if os.path.isdir(d):
                    shutil.rmtree(d)
                    removed.append(d)
                else:
                    if os.path.isfile(d):
                        os.remove(d)
                        removed.append(d)
        except Exception:
            continue
    try:
        subprocess.run(['security', 'delete-generic-password', '-s', 'Cursor Safe Storage'], capture_output=True, timeout=5)
    except Exception:
        pass
    try:
        subprocess.run(['/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister', '-kill', '-r', '-domain', 'local', '-domain', 'system', '-domain', 'user'], capture_output=True, timeout=15)
    except Exception:
        pass
    if not removed:
        return (False, '未找到 Cursor 安装，无需卸载')
    else:
        return (True, f'已彻底卸载 Cursor，清理了 {len(removed)} 个项目')
def _uninstall_windows(clean_data: bool) -> tuple[bool, str]:
    # irreducible cflow, using cdg fallback
    # ***<module>._uninstall_windows: Failure: Compilation Error
    removed = []
    appdata = os.getenv('LOCALAPPDATA') or ''
    roaming = os.getenv('APPDATA') or ''
    userprofile = os.getenv('USERPROFILE') or os.path.expanduser('~')
    actual_exe = _find_cursor_executable()
    actual_install_dir = None
    if actual_exe:
        exe_dir = os.path.dirname(actual_exe)
        parent = os.path.dirname(exe_dir)
        parent_name = os.path.basename(parent).lower()
        if os.path.basename(exe_dir).lower().startswith('app-') and parent_name in ['cursor', 'programs']:
            actual_install_dir = parent
        else:
            actual_install_dir = exe_dir
    for proc_name in ['Cursor.exe', 'cursor.exe']:
        try:
            _run_quiet(['taskkill', '/F', '/IM', proc_name, '/T'], timeout=10)
        except Exception:
            pass
    time.sleep(2)
    install_dirs = []
    for dirname in ['cursor', 'Cursor']:
        install_dirs.append(os.path.join(appdata, 'Programs', dirname))
        install_dirs.append(os.path.join(appdata, dirname))
    if actual_install_dir and actual_install_dir not in install_dirs:
            install_dirs.insert(0, actual_install_dir)
    uninstaller_candidates = []
    for base in install_dirs:
        if not os.path.isdir(base):
            continue
        else:
            uninstaller_candidates.append(os.path.join(base, 'Uninstall Cursor.exe'))
            uninstaller_candidates.append(os.path.join(base, 'unins000.exe'))
            uninstaller_candidates.append(os.path.join(base, 'Update.exe'))
    for uninstaller in uninstaller_candidates:
        if not os.path.isfile(uninstaller):
            continue
        else:
            try:
                name = os.path.basename(uninstaller).lower()
                if 'update.exe' in name:
                    _run_quiet([uninstaller, '--uninstall', '-s'], timeout=120)
                else:
                    _run_quiet([uninstaller, '/S'], timeout=120)
                time.sleep(2)
            except Exception:
                continue
    time.sleep(2)
    for d in install_dirs:
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)
            if not os.path.isdir(d):
                removed.append(d)
    if actual_exe and os.path.isfile(actual_exe):
            try:
                os.remove(actual_exe)
            except Exception:
                pass
            parent_dir = os.path.dirname(actual_exe)
            if os.path.isdir(parent_dir):
                shutil.rmtree(parent_dir, ignore_errors=True)
                if not os.path.isdir(parent_dir):
                    removed.append(parent_dir)
            if actual_install_dir and os.path.isdir(actual_install_dir):
                    shutil.rmtree(actual_install_dir, ignore_errors=True)
                    if not os.path.isdir(actual_install_dir):
                        removed.append(actual_install_dir)
    data_dirs = [os.path.join(roaming, 'Cursor'), os.path.join(appdata, 'Cursor'), os.path.join(appdata, 'cursor-updater'), os.path.join(userprofile, '.cursor'), os.path.join(userprofile, '.cursor-server')]
    for pattern in _glob.glob(os.path.join(appdata, 'Cursor*')):
        if os.path.isdir(pattern) and pattern not in data_dirs:
                data_dirs.append(pattern)
    for pattern in _glob.glob(os.path.join(userprofile, '.cursor*')):
        if os.path.isdir(pattern) and pattern not in data_dirs:
                data_dirs.append(pattern)
    for d in data_dirs:
        try:
            if os.path.isdir(d):
                shutil.rmtree(d, ignore_errors=True)
                removed.append(d)
            else:
                if os.path.isfile(d):
                    os.remove(d)
                    removed.append(d)
        except Exception:
            continue
    shortcut_dirs = [os.path.join(userprofile, 'Desktop'), os.path.join(roaming, 'Microsoft', 'Windows', 'Start Menu', 'Programs'), os.path.join(roaming, 'Microsoft', 'Windows', 'Start Menu', 'Programs', 'Cursor')]
    for shortcut_dir in shortcut_dirs:
        if not os.path.isdir(shortcut_dir):
            continue
        else:
            try:
                for f in os.listdir(shortcut_dir):
                    fp = os.path.join(shortcut_dir, f)
                    if 'cursor' in f.lower() and (f.endswith('.lnk') or os.path.isdir(fp)):
                        try:
                            if os.path.isdir(fp):
                                shutil.rmtree(fp, ignore_errors=True)
                            else:
                                os.remove(fp)
                            removed.append(fp)
                        except Exception:
                            pass
            except Exception:
                continue
    which_cursor = shutil.which('cursor')
    if which_cursor:
        try:
            os.remove(which_cursor)
            removed.append(which_cursor)
        except Exception:
            pass
    try:
        import winreg
        for hive_name, hive in [('HKCU', winreg.HKEY_CURRENT_USER)]:
            for subkey_path in ['Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall', 'Software']:
                try:
                    with winreg.OpenKey(hive, subkey_path) as key:
                        i = 0
                        keys_to_delete = []
                        while True:
                            try:
                                name = winreg.EnumKey(key, i)
                                if 'cursor' in name.lower():
                                    keys_to_delete.append(name)
                                i += 1
                            except OSError:
                                break
                        for name in keys_to_delete:
                            try:
                                winreg.DeleteKey(key, name)
                                removed.append(f'registry:{hive_name}\\{subkey_path}\\{name}')
                            except Exception:
                                pass
                except Exception:
                    pass
    except ImportError:
        pass
    if not removed:
        return (False, '未找到 Cursor 安装，无需卸载')
    else:
        return (True, f'已彻底卸载 Cursor，清理了 {len(removed)} 个项目')
def _uninstall_linux(clean_data: bool) -> tuple[bool, str]:
    removed = []
    home = os.path.expanduser('~')
    try:
        subprocess.run(['pkill', '-9', '-x', 'cursor'], capture_output=True, timeout=5)
        subprocess.run(['pkill', '-9', '-f', 'Cursor'], capture_output=True, timeout=5)
    except Exception:
        pass
    time.sleep(1)
    bin_paths = [os.path.expanduser('~/.local/bin/cursor'), '/usr/bin/cursor', '/usr/local/bin/cursor']
    for p in bin_paths:
        try:
            if os.path.exists(p) or os.path.islink(p):
                os.remove(p)
                removed.append(p)
        except Exception:
            continue
    install_dirs = ['/opt/Cursor-patched', '/opt/cursor', '/usr/share/cursor', os.path.join(home, '.local/share/cursor')]
    for d in install_dirs:
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)
            removed.append(d)
    for downloads in [os.path.join(home, 'Downloads'), os.path.join(home, '下载')]:
        if os.path.isdir(downloads):
            for f in _glob.glob(os.path.join(downloads, 'Cursor*.AppImage')):
                try:
                    os.remove(f)
                    removed.append(f)
                except Exception:
                    pass
    squashfs = os.path.join(home, 'squashfs-root')
    if os.path.isdir(squashfs):
        shutil.rmtree(squashfs, ignore_errors=True)
        removed.append(squashfs)
    try:
        r = subprocess.run(['dpkg', '-l', 'cursor'], capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and 'cursor' in (r.stdout or ''):
                subprocess.run(['sudo', 'apt', 'remove', '-y', 'cursor'], capture_output=True, timeout=60)
                removed.append('apt:cursor')
    except Exception:
        pass
    data_dirs = [os.path.join(home, '.config/Cursor'), os.path.join(home, '.config/cursor-updater'), os.path.join(home, '.cache/Cursor'), os.path.join(home, '.local/share/Cursor'), os.path.join(home, '.cursor'), os.path.join(home, '.cursor-server')]
    for pattern in _glob.glob(os.path.join(home, '.cursor*')):
        if pattern not in data_dirs:
            data_dirs.append(pattern)
    for d in data_dirs:
        try:
            if os.path.isdir(d):
                shutil.rmtree(d, ignore_errors=True)
                removed.append(d)
            else:
                if os.path.isfile(d):
                    os.remove(d)
                    removed.append(d)
        except Exception:
            continue
    desktop_dirs = [os.path.join(home, '.local/share/applications'), '/usr/share/applications']
    for dd in desktop_dirs:
        if not os.path.isdir(dd):
            continue
        else:
            for pattern in ['cursor*.desktop', 'co.anysphere.cursor*.desktop']:
                for f in _glob.glob(os.path.join(dd, pattern)):
                    try:
                        os.remove(f)
                        removed.append(f)
                    except Exception:
                        pass
    icon_dirs = [os.path.join(home, '.local/share/icons'), '/usr/share/icons/hicolor/512x512/apps', '/usr/share/icons/hicolor/256x256/apps', '/usr/share/icons/hicolor/128x128/apps', '/usr/share/pixmaps']
    for icon_dir in icon_dirs:
        if not os.path.isdir(icon_dir):
            continue
        else:
            for f in _glob.glob(os.path.join(icon_dir, 'cursor*')):
                try:
                    os.remove(f)
                    removed.append(f)
                except Exception:
                    pass
            for f in _glob.glob(os.path.join(icon_dir, 'co.anysphere.cursor*')):
                try:
                    os.remove(f)
                    removed.append(f)
                except Exception:
                    pass
    try:
        subprocess.run(['update-desktop-database', os.path.join(home, '.local/share/applications')], capture_output=True, timeout=10)
    except Exception:
        pass
    if not removed:
        return (False, '未找到 Cursor 安装，无需卸载')
    else:
        return (True, f'已彻底卸载 Cursor，清理了 {len(removed)} 个项目')