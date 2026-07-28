# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'main.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

global _SEH_FILTER
global _FAULT_LOG_FH
global _BOOT_LOCK_PATH
# ***<module>: Failure: Different bytecode
"""AI助手 - 入口文件（兼容 macOS Intel/Apple Silicon + Windows）"""
import sys
import os
import platform
import traceback
import logging
def _log_dir() -> str:
    system = platform.system()
    if system == 'Windows':
        base = os.environ.get('APPDATA') or os.path.expanduser('~')
        return os.path.join(base, 'WuxianAssistant')
    else:
        if system == 'Darwin':
            return os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'WuxianAssistant')
        else:
            return os.path.join(os.path.expanduser('~'), '.config', 'WuxianAssistant')
import time as _time
_SAFE_MODE = False
_BOOT_LOCK_PATH = ''
def _boot_lock_path() -> str:
    d = _log_dir()
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = os.path.expanduser('~')
    return os.path.join(d, 'boot.lock')
def _check_and_write_boot_lock() -> bool:
    """返回 True 表示上次未正常退出，应进入安全模式。"""
    global _BOOT_LOCK_PATH
    _BOOT_LOCK_PATH = _boot_lock_path()
    crashed = os.path.exists(_BOOT_LOCK_PATH)
    try:
        with open(_BOOT_LOCK_PATH, 'w', encoding='utf-8') as f:
            f.write(f'pid={os.getpid()}\nts={int(_time.time())}\n')
    except Exception:
        pass
    return crashed
def _clear_boot_lock():
    try:
        if _BOOT_LOCK_PATH and os.path.exists(_BOOT_LOCK_PATH):
            os.remove(_BOOT_LOCK_PATH)
    except Exception:
        return None
def _archive_previous_log_if_crashed(crashed: bool):
    """检测到上次崩溃时把现存 startup.log 改名为 startup.crash.<ts>.log。\n\n    避免新启动追加日志覆盖崩溃现场，便于客服取证。同时清理超过 5 个的旧\n    crash 日志，防止用户机器堆积。\n    """
    if not crashed:
        return None
    else:
        d = _log_dir()
        log_path = os.path.join(d, 'startup.log')
        if not os.path.exists(log_path):
            return None
        else:
            try:
                ts = int(_time.time())
                archive = os.path.join(d, f'startup.crash.{ts}.log')
                os.replace(log_path, archive)
            except Exception:
                return None
            try:
                crashes = sorted((os.path.join(d, f) for f in os.listdir(d) if f.startswith('startup.crash.') and f.endswith('.log')), key=lambda p: os.path.getmtime(p), reverse=True)
                for old in crashes[5:]:
                    try:
                        os.remove(old)
                    except Exception:
                        pass
            except Exception:
                return None
_SAFE_MODE = _check_and_write_boot_lock()
_archive_previous_log_if_crashed(_SAFE_MODE)
if _SAFE_MODE:
    os.environ['WUXIAN_NO_TRAY'] = '1'
    os.environ['WUXIAN_SAFE_MODE'] = '1'
def _setup_logging() -> str:
    """直接添加 FileHandler，不依赖 basicConfig，确保任何情况下都能写入日志。"""
    log_dir = _log_dir()
    try:
        os.makedirs(log_dir, exist_ok=True)
    except Exception:
        log_dir = os.path.expanduser('~')
    log_path = os.path.join(log_dir, 'startup.log')
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    for h in root.handlers[:]:
        if isinstance(h, logging.FileHandler):
            try:
                if os.path.abspath(h.baseFilename) == os.path.abspath(log_path):
                    root.removeHandler(h)
                    h.close()
            except Exception:
                pass
    try:
        fh = logging.FileHandler(log_path, mode='a', encoding='utf-8')
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(message)s'))
        root.addHandler(fh)
    except Exception:
        pass
    logging.info('============================================================')
    logging.info('AI助手 启动 — Python %s — %s %s', sys.version, platform.system(), platform.machine())
    logging.info('frozen=%s  argv=%s', getattr(sys, 'frozen', False), sys.argv)
    if _SAFE_MODE:
        logging.warning('检测到 boot.lock 残留 → 上次未正常退出，已进入【安全模式】（禁用托盘，跳过更新检查）')
    try:
        argv0 = sys.argv[0] if sys.argv else ''
        exe_basename = os.path.basename(argv0)
        if platform.system() == 'Windows' and exe_basename:
                try:
                    exe_basename.encode('ascii')
                except UnicodeEncodeError:
                    logging.warning('可执行文件名含非 ASCII 字符: %r —— 这是一个已知会让Qt window.show() 在部分环境（指纹浏览器/沙箱/严格杀软）下静默失败的诱因。建议把 .exe 改名为纯英文，或升级到新版安装包（文件名为 AIAssistant.exe）。', exe_basename)
    except Exception:
        pass
    return log_path
_LOG_PATH = _setup_logging()
logging.info('标准库导入完成，准备导入第三方库...')
_FAULT_LOG_FH = None
def _install_native_crash_handlers():
    global _SEH_FILTER
    global _FAULT_LOG_FH
    # ***<module>._install_native_crash_handlers: Failure: Different bytecode
    try:
        import faulthandler
        _FAULT_LOG_FH = open(_LOG_PATH, 'a', encoding='utf-8', buffering=1)
        try:
            _FAULT_LOG_FH.write('\n--- faulthandler enabled ---\n')
            _FAULT_LOG_FH.flush()
        except Exception:
            pass
        faulthandler.enable(file=_FAULT_LOG_FH, all_threads=True)
    except Exception as e:
        logging.warning('faulthandler 启用失败: %s', e)
    if platform.system()!= 'Windows':
        return None
    else:
        try:
            import ctypes
            from ctypes import wintypes
            ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32
            class _EXCEPTION_RECORD(ctypes.Structure):
                # return None
                pass
            _EXCEPTION_RECORD._fields_ = [('ExceptionCode', wintypes.DWORD), ('ExceptionFlags', wintypes.DWORD), ('ExceptionRecord', ctypes.POINTER(_EXCEPTION_RECORD)), ('ExceptionAddress', ctypes.c_void_p), ('NumberParameters', wintypes.DWORD), ('ExceptionInformation', ULONG_PTR * 15)]
            class _CONTEXT(ctypes.Structure):
                _fields_ = [('Placeholder', ctypes.c_byte * 1232)]
            class _EXCEPTION_POINTERS(ctypes.Structure):
                _fields_ = [('ExceptionRecord', ctypes.POINTER(_EXCEPTION_RECORD)), ('ContextRecord', ctypes.POINTER(_CONTEXT))]
            kernel32 = ctypes.windll.kernel32
            psapi = ctypes.windll.psapi
            def _resolve_module(addr):
                try:
                    if not addr:
                        return ('?', 0)
                    hmod = wintypes.HMODULE()
                    if not kernel32.GetModuleHandleExW(4, ctypes.c_void_p(addr), ctypes.byref(hmod)):
                        return ('?', 0)
                    buf = ctypes.create_unicode_buffer(520)
                    psapi.GetModuleFileNameExW(kernel32.GetCurrentProcess(), hmod, buf, 520)
                    base = ctypes.cast(hmod, ctypes.c_void_p).value or 0
                    offset = addr - base if addr >= base else 0
                    return (os.path.basename(buf.value) or '?', offset)
                except Exception:
                    return ('?', 0)
            FILTER_PROTO = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.POINTER(_EXCEPTION_POINTERS))
            def _crash_filter(ep_ptr):
                if not ep_ptr:
                    return 0
                ep = ep_ptr.contents
                rec = ep.ExceptionRecord.contents if ep.ExceptionRecord else None
                code = int(rec.ExceptionCode) & 4294967295 if rec else 0
                addr = int(rec.ExceptionAddress or 0) if rec else 0
                mod, offset = _resolve_module(addr)
                line = f'\n!!! NATIVE CRASH: code=0x{code:08x} address=0x{addr:016x} module={mod} offset=0x{offset:x}\n'
                try:
                    if _FAULT_LOG_FH and (not _FAULT_LOG_FH.closed):
                        _FAULT_LOG_FH.write(line)
                        _FAULT_LOG_FH.flush()
                except Exception:
                    pass
                try:
                    with open(os.path.join(_log_dir(), 'last_native_crash.txt'), 'w', encoding='utf-8') as f:
                        f.write(line)
                except Exception:
                    pass
                return 0
            _SEH_FILTER = FILTER_PROTO(_crash_filter)
            kernel32.SetUnhandledExceptionFilter.argtypes = [FILTER_PROTO]
            kernel32.SetUnhandledExceptionFilter.restype = ctypes.c_void_p
            kernel32.SetUnhandledExceptionFilter(_SEH_FILTER)
            logging.info('Windows SEH crash filter 已安装')
        except Exception as e:
            logging.warning('安装 Windows SEH crash filter 失败: %s', e)
_SEH_FILTER = None
_install_native_crash_handlers()
def _ensure_ca_bundle():
    # irreducible cflow, using cdg fallback
    # ***<module>._ensure_ca_bundle: Failure: Compilation Error
    try:
        import certifi
    except Exception as e:
        logging.warning('certifi 不可用，跳过 CA bundle 修复: %s', e)
        return None
    try:
        src = certifi.where()
    except Exception:
        src = ''
    if platform.system() == 'Windows':
        candidates = [os.environ.get('PROGRAMDATA'), os.environ.get('LOCALAPPDATA'), os.environ.get('APPDATA')]
    else:
        candidates = [os.path.join(os.path.expanduser('~'), '.cache'), os.path.expanduser('~')]
    def _is_ascii(s: str) -> bool:
        try:
            s.encode('ascii')
        except (UnicodeEncodeError, AttributeError):
            return False
        else:
            return True
    dst_dir = ''
    for base in candidates:
        try:
            if not base:
                continue
            cand = os.path.join(base, 'WuxianAssistant')
            os.makedirs(cand, exist_ok=True)
            probe = os.path.join(cand, '.ca_write_test')
            with open(probe, 'w') as f:
                f.write('ok')
            os.remove(probe)
            dst_dir = cand
            if _is_ascii(cand):
                break
        except Exception:
            continue
    dst = ''
    if dst_dir:
        dst = os.path.join(dst_dir, 'cacert.pem')
        try:
            content = b''
            if src and os.path.exists(src):
                with open(src, 'rb') as fsrc:
                    content = fsrc.read()
            if not content:
                try:
                    content = certifi.contents().encode('utf-8')
                except Exception:
                    content = b''
            if content:
                with open(dst, 'wb') as fdst:
                    fdst.write(content)
            else:
                if not os.path.exists(dst):
                    dst = ''
        except Exception as e:
            logging.warning('复制 cacert.pem 到稳定路径失败: %s', e)
            dst = ''
    final = ''
    if dst and os.path.exists(dst):
        final = dst
    else:
        if src and os.path.exists(src):
                final = src
    if final:
        os.environ['SSL_CERT_FILE'] = final
        os.environ['REQUESTS_CA_BUNDLE'] = final
        logging.info('CA bundle 已就绪: %s', final)
    else:
        logging.error('CA bundle 未找到，HTTPS 请求可能失败')
_ensure_ca_bundle()
def _show_fatal_error(title: str, message: str):
    """在 windowed 模式下也能弹出错误对话框。Qt 未必可用，用 ctypes 兜底。"""
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
        _app = QApplication.instance() or QApplication(sys.argv)
        box = QMessageBox()
        box.setWindowTitle(title)
        box.setText(message)
        box.setIcon(QMessageBox.Icon.Critical)
        box.exec()
    except Exception:
        pass
    else:
        return
    if platform.system() == 'Windows':
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message, title, 16)
        except Exception:
            return None
def _check_windows_version_and_warn() -> bool:
    # irreducible cflow, using cdg fallback
    """返回 True 表示版本 OK；False 表示版本太低且已弹窗，调用方应直接退出。"""
    # ***<module>._check_windows_version_and_warn: Failure: Compilation Error
    if platform.system()!= 'Windows':
        return True
    import ctypes
    from ctypes import wintypes
    class _OSVERSIONINFOEXW(ctypes.Structure):
        # ***<module>._check_windows_version_and_warn._OSVERSIONINFOEXW: Failure detected at line number 220 and instruction offset 10: Different bytecode
        _fields_ = [('dwOSVersionInfoSize', wintypes.DWORD), ('dwMajorVersion', wintypes.DWORD), ('dwMinorVersion', wintypes.DWORD), ('dwBuildNumber', wintypes.DWORD), ('dwPlatformId', wintypes.DWORD), ('szCSDVersion', wintypes.WCHAR * 128), ('wServicePackMajor', wintypes.WORD), ('wServicePackMinor', wintypes.WORD), ('wSuiteMask', wintypes.WORD), ('wProductType', ctypes.c_byte), ('wReserved', ctypes.c_byte)]
    info = _OSVERSIONINFOEXW()
    info.dwOSVersionInfoSize = ctypes.sizeof(_OSVERSIONINFOEXW)
    rtl_get_version = ctypes.windll.ntdll.RtlGetVersion
    rtl_get_version.argtypes = [ctypes.POINTER(_OSVERSIONINFOEXW)]
    rtl_get_version.restype = ctypes.c_long
    try:
        rtl_get_version(ctypes.byref(info))
        build = int(info.dwBuildNumber)
        major = int(info.dwMajorVersion)
        logging.info('Windows 真实版本: %d.%d Build %d', major, info.dwMinorVersion, build)
        if major < 10 or (major == 10 and build < 17763):
            logging.critical('Windows 版本过低（Build %d），PySide6 6.5+ 要求 Build 17763(1809)+', build)
            _show_fatal_error('AI助手 — 系统版本过低', '您当前的 Windows 10 版本太旧（Build {}）。\n\nAI助手要求 Windows 10 1809（Build 17763）及以上版本。\n\n解决方法：\n1. 打开 设置 → 更新和安全 → 检查更新，把 Windows 10 升级到\n   21H2 或 22H2（最新累积更新）。\n2. 升级完成后重启电脑，再打开 AI助手。\n\n如已升级仍报错，请把 %APPDATA%\\WuxianAssistant\\startup.log\n文件发送给客服。'.format(build))
            return False
    except Exception as e:
        logging.warning('无法检测 Windows 版本: %s', e)
    return True
def _harden_qt_loader():
    """让 Qt 一定加载我们打包的插件 / DLL，避免 PATH 上其他 Qt 软件污染。\n\n    必须在 `from PySide6 ...` 之前调用。\n    """
    if not getattr(sys, 'frozen', False):
        return None
    else:
        base = getattr(sys, '_MEIPASS', '')
        if not base or not os.path.isdir(base):
            return None
        else:
            plugins_root = ''
            for sub in [os.path.join('PySide6', 'plugins'), os.path.join('PySide6', 'Qt6', 'plugins'), 'plugins']:
                p = os.path.join(base, sub)
                if os.path.isdir(os.path.join(p, 'platforms')):
                    plugins_root = p
                    break
            if plugins_root:
                os.environ['QT_QPA_PLATFORM_PLUGIN_PATH'] = os.path.join(plugins_root, 'platforms')
                os.environ['QT_PLUGIN_PATH'] = plugins_root
                logging.info('Qt 插件路径已锁定: %s', plugins_root)
            else:
                logging.error('未在 _MEIPASS 中找到 Qt platforms 目录！base=%s', base)
            os.environ['PATH'] = base + os.pathsep + os.environ.get('PATH', '')
            if platform.system() == 'Windows':
                try:
                    if hasattr(os, 'add_dll_directory'):
                        os.add_dll_directory(base)
                        if plugins_root:
                            os.add_dll_directory(plugins_root)
                        pyside_dir = os.path.join(base, 'PySide6')
                        if os.path.isdir(pyside_dir):
                            os.add_dll_directory(pyside_dir)
                except Exception as e:
                    logging.warning('os.add_dll_directory 失败: %s', e)
                if plugins_root:
                    qwin = os.path.join(plugins_root, 'platforms', 'qwindows.dll')
                    if not os.path.exists(qwin):
                        logging.critical('qwindows.dll 缺失: %s', qwin)
                        _show_fatal_error('AI助手 — Qt 平台插件缺失', '检测到必要文件 qwindows.dll 不存在，最可能的原因是：\n\n1. 杀毒软件（360、火绒、Windows Defender）误删了文件。\n2. 解压过程不完整，请重新下载安装。\n\n建议把 AI助手安装目录添加到杀毒软件白名单后，重新解压或重装。\n\n缺失路径：\n' + qwin)
                        sys.exit(1)
if not _check_windows_version_and_warn():
    _clear_boot_lock()
    sys.exit(1)
_harden_qt_loader()
def _maybe_enable_qt_verbose():
    # irreducible cflow, using cdg fallback
    # ***<module>._maybe_enable_qt_verbose: Failure: Compilation Error
    try:
        exe = os.path.basename(sys.executable).lower() if getattr(sys, 'frozen', False) else ''
        is_debug_build = 'debug' in exe
        if is_debug_build or os.environ.get('WUXIAN_QT_DEBUG') == '1':
            os.environ['QT_DEBUG_PLUGINS'] = '1'
            os.environ['QT_LOGGING_RULES'] = 'qt.qpa.*=true'
            logging.info('已开启 Qt 详细日志（QT_DEBUG_PLUGINS=1）')
    except Exception:
        return None
_maybe_enable_qt_verbose()
try:
    logging.info('导入 PySide6...')
    from PySide6.QtWidgets import QApplication, QMessageBox, QLabel
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtGui import QFont, QIcon
    logging.info('PySide6 导入成功')
    logging.info('导入 ui.main_window...')
    from ui.main_window import MainWindow
    logging.info('ui.main_window 导入成功')
except Exception:
    msg = traceback.format_exc()
    logging.critical('模块导入失败:\n%s', msg)
    _show_fatal_error('AI助手 — 启动失败（模块加载错误）', f'程序无法加载必要的组件，请将以下日志文件发送给客服：\n{_LOG_PATH}\n\n错误详情：\n{msg[(-800):]}')
    sys.exit(1)
class _App(QApplication):
    """禁止所有 QMessageBox 中的文字被选中/复制，同时处理 macOS Dock 激活事件。"""
    def __init__(self, argv):
        super().__init__(argv)
        self._main_window = None
    def set_main_window(self, window):
        self._main_window = window
    def notify(self, obj, event):
        if isinstance(obj, QMessageBox) and event.type() == QEvent.Type.Show:
                for label in obj.findChildren(QLabel):
                    label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        return super().notify(obj, event)
    def event(self, event):
        if event.type() == QEvent.Type.ApplicationActivate and self._main_window:
                w = self._main_window
                if not w.isVisible():
                    w.show()
                w.raise_()
                w.activateWindow()
        return super().event(event)
def _pick_font() -> QFont:
    """根据操作系统选择最佳中文字体"""
    system = platform.system()
    font = QFont()
    if system == 'Darwin':
        for candidate in ['PingFang SC', 'Hiragino Sans GB', 'Helvetica Neue']:
            font.setFamily(candidate)
            if font.exactMatch():
                break
        else:
            font = QFont()
    else:
        if system == 'Windows':
            for candidate in ['Microsoft YaHei UI', 'Microsoft YaHei', 'Segoe UI']:
                font.setFamily(candidate)
                if font.exactMatch():
                    break
            else:
                font = QFont()
        else:
            for candidate in ['Noto Sans CJK SC', 'WenQuanYi Micro Hei', 'Sans']:
                font.setFamily(candidate)
                if font.exactMatch():
                    break
            else:
                font = QFont()
    font.setPointSize(13)
    return font
def main():
    def _handle_exception(exc_type, exc_value, exc_tb):
        msg = ''.join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logging.critical('未捕获的异常:\n%s', msg)
        _show_fatal_error('AI助手 — 运行时错误', f'程序遇到了意外错误。\n\n请将以下日志文件发送给客服以协助排查：\n{_LOG_PATH}\n\n错误信息：\n{exc_type.__name__}: {exc_value}')
        sys.__excepthook__(exc_type, exc_value, exc_tb)
    sys.excepthook = _handle_exception
    try:
        if platform.system() == 'Windows':
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('com.ai.assistant')
            except Exception:
                pass
        if hasattr(Qt, 'HighDpiScaleFactorRoundingPolicy'):
            QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        app = _App(sys.argv)
        app.setFont(_pick_font())
        if getattr(sys, 'frozen', False):
            base = sys._MEIPASS
        else:
            base = os.path.dirname(os.path.abspath(__file__))
        icon_path = os.path.join(base, 'assets', 'ai-icon-neon.png')
        if os.path.exists(icon_path):
            app.setWindowIcon(QIcon(icon_path))
        logging.info('正在启动本地服务...')
        from core.seamless_server import start_server, stop_server
        _seamless_err = start_server()
        if _seamless_err:
            logging.error('[main] 本地服务启动失败: %s', _seamless_err)
            try:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.warning(None, 'AI助手 — 本地服务启动失败', f'{_seamless_err}\n\n无感换号功能将无法使用，其他功能可正常使用。')
            except Exception:
                pass
        else:
            logging.info('本地服务已启动，正在创建主窗口...')
        window = MainWindow()
        app.set_main_window(window)
        window.show()
        logging.info('主窗口已显示，进入事件循环。')
        exit_code = app.exec()
        stop_server()
        _clear_boot_lock()
        logging.info('程序正常退出，exit_code=%d', exit_code)
        sys.exit(exit_code)
    except Exception:
        msg = traceback.format_exc()
        logging.critical('main() 抛出异常:\n%s', msg)
        _show_fatal_error('AI助手 — 启动失败', f'程序无法启动，请将以下日志文件发送给客服：\n{_LOG_PATH}\n\n错误详情：\n{msg[(-800):]}')
        sys.exit(1)
if __name__ == '__main__':
    main()