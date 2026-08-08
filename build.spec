# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — 打包 Cursor 号池助手为 Windows exe（目录版）。"""
import os

from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

certifi_datas = collect_data_files('certifi')
icon_file = os.path.join('assets', 'app.ico')
app_datas = [('assets', 'assets')] if os.path.isfile(icon_file) else []

hiddenimports = [
    'app_paths',
    'app_icon',
    'version',
    'app',
    'account_store',
    'account_probe_bridge',
    'auth_state',
    'config_bundle',
    'db_backup_bridge',
    'seamless_bootstrap',
    'startup_splash',
    'switch_bridge',
    'ui_styles',
    'api.client',
    'Crypto',
    'Crypto.Cipher',
    'Crypto.Cipher.AES',
    'Crypto.Util',
    'Crypto.Util.Padding',
    'core',
    'core.account_probe',
    'core.cursor_auth',
    'core.cursor_db_backup',
    'core.cursor_injector',
    'core.cursor_patch',
    'core.cursor_process',
    'core.machine_reset',
    'core.seamless_server',
    'core.seamless_switch',
]

a = Analysis(
    ['run.py'],
    pathex=['src', 'tools/pool_tester'],
    binaries=[],
    datas=certifi_datas + app_datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['playwright', 'httpx', 'jwcrypto', 'tkinter'],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='CursorPoolAssistant',
    icon=icon_file if os.path.isfile(icon_file) else None,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='CursorPoolAssistant',
)
