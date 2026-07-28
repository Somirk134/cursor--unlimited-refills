# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'core\\app_updater.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""客户端内置更新：下载新版本 → SHA256 校验 → 分平台原地安装并自动重启。\n\n设计要点（对齐\"全自动\"：软件内下载 + 自动安装 + 自动重启）：\n- 下载：requests 流式下载，带进度回调与取消标志。\n- 校验：若服务端提供 sha256 则强制校验，不匹配拒绝安装；未提供则跳过。\n- 安装：正在运行的程序无法覆盖自身，故写一个\"守护脚本\"，\n  等当前进程退出后再替换文件并重新拉起，脚本以脱离进程方式启动。\n    * Windows：onedir .zip → 解压后 bat 等进程退出、robocopy 覆盖安装目录并重启（当前发布方式）；\n              onefile .exe → bat 等进程退出后覆盖并重启；文件名含 setup → 直接运行安装包。\n    * macOS：.dmg / .zip → 挂载/解压取出 .app，安全换位（先暂存再原子替换），去隔离后 open 重启。\n    * Linux：单文件二进制 → 覆盖当前可执行文件并重新拉起。\n- 仅在打包环境（sys.frozen）下可用；开发环境返回失败，由调用方回退到浏览器下载。\n"""
from __future__ import annotations
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import zipfile
from typing import Callable, Optional
def is_frozen() -> bool:
    """是否为 PyInstaller 打包后的可执行程序。"""
    return bool(getattr(sys, 'frozen', False))
def _current_executable() -> str:
    return os.path.abspath(sys.executable)
def _macos_app_bundle() -> Optional[str]:
    """从 sys.executable 反推 .app 包根目录（.app/Contents/MacOS/<bin>）。"""
    exe = _current_executable()
    contents_macos = os.path.dirname(exe)
    contents = os.path.dirname(contents_macos)
    app = os.path.dirname(contents)
    if app.endswith('.app') and os.path.isdir(app):
        return app
    else:
        return None
def suggested_filename(url: str) -> str:
    """从下载链接猜测本地文件名（保留扩展名，供分平台安装逻辑判断类型）。"""
    try:
        name = os.path.basename(urllib.parse.urlparse(url).path)
    except Exception:
        name = ''
    return name or 'aizs_update.bin'
def update_dir() -> str:
    """更新工作目录（下载包、解压、守护脚本都放这里）。\n\n    优先放在 **AI 助手安装目录的同级**（安装目录父目录下的 aizs_update）：\n    - 与程序同盘同目录树 → 避免跨盘 move/robocopy 失败，也便于排查；\n    - 放「同级」而非安装目录内部 → 防止 robocopy /E 覆盖时把更新目录递归拷进自身。\n    该位置不可写（如装在 Program Files 无权限）时，回退系统临时目录。\n    """
    if is_frozen():
        try:
            if sys.platform == 'darwin':
                app = _macos_app_bundle()
                base = os.path.dirname(app) if app else os.path.dirname(_current_executable())
            else:
                install_dir = os.path.dirname(_current_executable())
                base = os.path.dirname(install_dir) or install_dir
            d = os.path.join(base, 'aizs_update')
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, '.wtest')
            with open(probe, 'w') as f:
                f.write('1')
            os.remove(probe)
            return d
        except Exception:
            pass
    d = os.path.join(tempfile.gettempdir(), 'aizs_update')
    os.makedirs(d, exist_ok=True)
    return d
def download_update(url: str, dest: str, progress_cb: Optional[Callable[[int, int], None]]=None, cancel_flag: Optional[Callable[[], bool]]=None, timeout: float=30.0) -> str:
    """流式下载到 dest，progress_cb(done_bytes, total_bytes)，cancel_flag() 返回 True 则中止。"""
    import requests
    tmp = dest + '.part'
    with requests.get(url, stream=True, timeout=(timeout, timeout)) as r:
        r.raise_for_status()
        total = int(r.headers.get('Content-Length') or 0)
        done = 0
        with open(tmp, 'wb') as f:
            for chunk in r.iter_content(chunk_size=262144):
                if cancel_flag and cancel_flag():
                    raise RuntimeError('cancelled')
                else:
                    if chunk:
                        f.write(chunk)
                        done += len(chunk)
                        if progress_cb:
                            progress_cb(done, total)
    if os.path.exists(dest):
        try:
            os.remove(dest)
        except OSError:
            pass
    os.replace(tmp, dest)
    return dest
def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1048576), b''):
            h.update(block)
    return h.hexdigest()
def verify_sha256(path: str, expected: str) -> bool:
    """服务端未提供 sha256（空串）时视为跳过校验，返回 True。"""
    expected = (expected or '').strip().lower()
    if not expected:
        return True
    else:
        return sha256_of(path).lower() == expected
def apply_update(downloaded_path: str) -> tuple[bool, str]:
    # irreducible cflow, using cdg fallback
    """启动守护脚本完成\"退出→替换→重启\"。成功返回 (True, stage)，调用方随后退出进程。"""
    # ***<module>.apply_update: Failure: Compilation Error
    if not is_frozen():
        return (False, '开发环境（未打包）不支持内置安装')
    try:
        if sys.platform == 'win32':
            return _apply_windows(downloaded_path)
        if sys.platform == 'darwin':
            return _apply_macos(downloaded_path)
        if sys.platform.startswith('linux'):
            return _apply_linux(downloaded_path)
        return (False, '不支持的平台')
    except Exception as e:
        return (False, f'安装准备失败：{e}')
_DETACHED = 8
_NEW_GROUP = 512
_NO_WINDOW = 134217728
def _win_wait_kill(pid: int) -> str:
    """生成\"等待旧进程退出，超时则强杀\"的 bat 片段。\n\n    只用 QApplication.quit() 时，进程可能因非守护线程（HTTP 服务/用量轮询等）不真正退出，\n    导致守护脚本在 :wait 死等。这里最多等 ~8s，仍在则 taskkill /F 强杀，保证后续覆盖能进行。\n    """
    return f'set /a waited=0\r\n:wait\r\ntasklist /FI \"PID eq {pid}\" 2>nul | find \"{pid}\" >nul\r\nif errorlevel 1 goto gone\r\nset /a waited+=1\r\nif %waited% geq 8 (\r\n  taskkill /F /PID {pid} >nul 2>&1\r\n  timeout /t 2 /nobreak >nul\r\n  goto gone\r\n)\r\ntimeout /t 1 /nobreak >nul\r\ngoto wait\r\n:gone\r\ntimeout /t 1 /nobreak >nul\r\n'
def _apply_windows(new_path: str) -> tuple[bool, str]:
    cur = _current_executable()
    pid = os.getpid()
    name = os.path.basename(new_path).lower()
    if name.endswith('.zip'):
        return _apply_windows_zip(new_path, cur, pid)
    else:
        if name.endswith('.exe') and ('setup' in name or 'install' in name):
            subprocess.Popen([new_path], creationflags=_DETACHED | _NEW_GROUP)
            return (True, 'installer')
        else:
            bat = os.path.join(update_dir(), 'aizs_apply.bat')
            script = '@echo off\r\nchcp 65001 >nul\r\n' + _win_wait_kill(pid) + f'set /a tries=0\r\n:trymove\r\nmove /y \"{new_path}\" \"{cur}\" >nul 2>&1\r\nif errorlevel 1 (\r\n  set /a tries+=1\r\n  if %tries% lss 15 (\r\n    timeout /t 1 /nobreak >nul\r\n    goto trymove\r\n  )\r\n)\r\nif exist \"{new_path}\" powershell -NoProfile -WindowStyle Hidden -Command \"Add-Type -AssemblyName PresentationFramework;[void][System.Windows.MessageBox]::Show(\'自动更新未能覆盖旧文件，本次仍运行旧版本。请稍后重试更新或手动安装。\',\'续杯助手 · 更新未完成\',0,48)\"\r\nstart \"\" \"{cur}\"\r\ndel \"%~f0\"\r\n'
            with open(bat, 'w', encoding='utf-8') as f:
                f.write(script)
            subprocess.Popen(['cmd', '/c', bat], creationflags=_DETACHED | _NEW_GROUP | _NO_WINDOW)
            return (True, 'swap')
def _apply_windows_zip(zip_path: str, cur: str, pid: int) -> tuple[bool, str]:
    """onedir 压缩包更新：Python 端先解压，再由 bat 覆盖安装目录并重启。\n\n    - 安装目录 = 当前 exe 所在目录（onedir 根）。\n    - 解压后自动定位包含同名 exe 的目录作为新文件源（兼容 zip 内是否带顶层文件夹）。\n    - 用 robocopy /E 覆盖增量拷贝（不删除用户可能新增的文件），拷完重启。\n    """
    install_dir = os.path.dirname(cur)
    exe_name = os.path.basename(cur)
    extract_root = os.path.join(update_dir(), 'win_extract')
    shutil.rmtree(extract_root, ignore_errors=True)
    os.makedirs(extract_root, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(extract_root)
    src = extract_root
    for root, _dirs, files in os.walk(extract_root):
        if exe_name.lower() in [f.lower() for f in files]:
            src = root
            break
    src_exe = os.path.join(src, exe_name)
    fail_msg = '自动更新覆盖失败，安装文件可能不完整。已为你打开新版本文件夹并直接启动新版本；若运行异常，请手动将该文件夹内所有文件复制到安装目录覆盖。'
    bat = os.path.join(update_dir(), 'aizs_apply.bat')
    script = '@echo off\r\nchcp 65001 >nul\r\n' + _win_wait_kill(pid) + f'robocopy \"{src}\" \"{install_dir}\" /E /R:3 /W:1 /NFL /NDL /NJH /NJS /NP >nul\r\nset RC=%ERRORLEVEL%\r\nif not exist \"{cur}\" goto failed\r\nif %RC% geq 8 goto failed\r\nstart \"\" \"{cur}\"\r\nrmdir /s /q \"{extract_root}\" >nul 2>&1\r\ndel \"{zip_path}\" >nul 2>&1\r\ndel \"%~f0\"\r\ngoto :eof\r\n:failed\r\npowershell -NoProfile -WindowStyle Hidden -Command \"Add-Type -AssemblyName PresentationFramework;[void][System.Windows.MessageBox]::Show(\'{fail_msg}\',\'续杯助手 · 更新未完成\',0,48)\"\r\nif exist \"{src_exe}\" start \"\" \"{src_exe}\"\r\nexplorer \"{src}\"\r\ndel \"%~f0\"\r\n'
    with open(bat, 'w', encoding='utf-8') as f:
        f.write(script)
    subprocess.Popen(['cmd', '/c', bat], creationflags=_DETACHED | _NEW_GROUP | _NO_WINDOW)
    return (True, 'zip')
def _apply_macos(pkg_path: str) -> tuple[bool, str]:
    # ***<module>._apply_macos: Failure: Compilation Error
    app = _macos_app_bundle()
    if not app:
        return (False, '未找到 .app 安装位置')
    else:
        pid = os.getpid()
        lower = pkg_path.lower()
        if lower.endswith('.dmg'):
            extract = f'MNT=$(mktemp -d /tmp/aizs_upd.XXXXXX)\nhdiutil attach \"{pkg_path}\" -nobrowse -noautoopen -mountpoint \"$MNT\" >/dev/null 2>&1 || exit 1\nSRC=$(ls -d \"$MNT\"/*.app 2>/dev/null | head -1)\nif [ -z \"$SRC\" ]; then hdiutil detach \"$MNT\" >/dev/null 2>&1; rmdir \"$MNT\" 2>/dev/null; exit 1; fi\n'
            cleanup = 'hdiutil detach \"$MNT\" >/dev/null 2>&1\nrmdir \"$MNT\" 2>/dev/null\n'
        else:
            if lower.endswith('.zip'):
                extract = f'MNT=$(mktemp -d /tmp/aizs_upd.XXXXXX)\nditto -x -k \"{pkg_path}\" \"$MNT\" >/dev/null 2>&1 || unzip -q \"{pkg_path}\" -d \"$MNT\" >/dev/null 2>&1 || exit 1\nSRC=$(find \"$MNT\" -maxdepth 2 -name \"*.app\" 2>/dev/null | head -1)\nif [ -z \"$SRC\" ]; then rm -rf \"$MNT\"; exit 1; fi\n'
                cleanup = 'rm -rf \"$MNT\"\n'
            else:
                return (False, '不支持的 macOS 安装包类型（需 .dmg 或 .zip）')
        sh = os.path.join(update_dir(), 'aizs_apply.sh')
        script = f'#!/bin/bash\nPID={pid}\nAPP=\"{app}\"\nPKG=\"{pkg_path}\"\nwhile kill -0 \"$PID\" 2>/dev/null; do sleep 0.5; done\nsleep 1\n{extract}STAGE=\"$APP.new\"\nrm -rf \"$STAGE\"\ncp -R \"$SRC\" \"$STAGE\" || {{ ' + cleanup.replace('\n', ' ') + f' open \"$APP\"; rm -f \"$0\"; exit 1; }}\nxattr -cr \"$STAGE\" 2>/dev/null\n{cleanup}rm -rf \"$APP.old\"\nif mv \"$APP\" \"$APP.old\" 2>/dev/null && mv \"$STAGE\" \"$APP\" 2>/dev/null; then\n  rm -rf \"$APP.old\"\nelse\n  rm -rf \"$STAGE\"\n  [ -d \"$APP.old\" ] && [ ! -d \"$APP\" ] && mv \"$APP.old\" \"$APP\"\nfi\nrm -f \"$PKG\"\nopen \"$APP\"\nrm -f \"$0\"\n'
        with open(sh, 'w') as f:
            f.write(script)
        os.chmod(sh, 493)
        subprocess.Popen(['/bin/bash', sh], start_new_session=True)
        return (True, 'dmg' if lower.endswith('.dmg') else 'zip')
def _apply_linux(new_path: str) -> tuple[bool, str]:
    cur = _current_executable()
    pid = os.getpid()
    sh = os.path.join(update_dir(), 'aizs_apply.sh')
    script = f'#!/bin/bash\nPID={pid}\nNEW=\"{new_path}\"\nCUR=\"{cur}\"\nwhile kill -0 \"$PID\" 2>/dev/null; do sleep 0.5; done\nsleep 1\ncp \"$NEW\" \"$CUR\" 2>/dev/null && chmod +x \"$CUR\" 2>/dev/null\nrm -f \"$NEW\"\nnohup \"$CUR\" >/dev/null 2>&1 &\nrm -f \"$0\"\n'
    with open(sh, 'w') as f:
        f.write(script)
    os.chmod(sh, 493)
    subprocess.Popen(['/bin/bash', sh], start_new_session=True)
    return (True, 'binary')