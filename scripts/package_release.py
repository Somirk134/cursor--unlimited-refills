"""Build and zip a distributable Windows release package."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src')
DIST_DIR = os.path.join(ROOT, 'dist', 'CursorPoolAssistant')
RELEASE_DIR = os.path.join(ROOT, 'release')
RELEASE_ASSETS = (os.path.join(RELEASE_DIR, '启动.bat'),)


def _usage_text(version: str) -> str:
    return f"""Cursor 号池助手 — 使用说明
版本：{version}

【系统要求】
- Windows 10 / 11（64 位）
- 无需安装 Python
- 建议已安装 Cursor 编辑器

【安装与启动】
1. 将整个文件夹解压到任意位置（路径尽量不要含特殊字符）
2. 双击「启动.bat」或「CursorPoolAssistant.exe」运行
3. 首次运行会在本目录自动创建 data 文件夹，用于保存本地配置和账号库

【注意事项】
- 请保持文件夹完整，不要只复制 exe；程序依赖同目录下的其他文件
- 若 Windows 提示“未知发布者”，点“更多信息”→“仍要运行”（未签名软件的常见提示）
- 若被杀毒软件拦截，请将整个文件夹加入信任/白名单
- 授权与设备信息保存在：%APPDATA%\\WuxianAssistant\\
- 本地账号库保存在：本目录\\data\\

【常见问题】
1. 打不开 / 闪退
   - 查看本目录\\data\\startup_error.log
   - 确认是 64 位 Windows，且解压完整

2. 换号失败
   - 确认 Cursor 已安装且能正常打开
   - 在软件里检查 Cursor 路径是否正确

3. 多台电脑使用
   - 直接复制整个文件夹即可；每台电脑会各自生成 data 与授权目录

【文件说明】
- CursorPoolAssistant.exe  主程序
- 启动.bat                 快捷启动（推荐）
- data\\                    本地配置与账号库（运行后生成）
- _internal\\               程序运行依赖（请勿删除）

如有问题，请联系分发者获取支持。
"""


def _load_version() -> tuple[str, str]:
    sys.path.insert(0, SRC)
    try:
        from version import APP_NAME, APP_VERSION
        return APP_NAME, APP_VERSION
    finally:
        if SRC in sys.path:
            sys.path.remove(SRC)


def _run_build() -> None:
    icon_file = os.path.join(ROOT, 'assets', 'app.ico')
    if not os.path.isfile(icon_file):
        subprocess.run([sys.executable, os.path.join(ROOT, 'assets', 'generate_icon.py')], cwd=ROOT, check=True)
    subprocess.run(
        [sys.executable, '-m', 'PyInstaller', 'build.spec', '--noconfirm', '--clean'],
        cwd=ROOT,
        check=True,
    )


def _stage_release_files(version: str) -> None:
    if not os.path.isdir(DIST_DIR):
        raise FileNotFoundError(f'未找到打包目录: {DIST_DIR}')

    for src in RELEASE_ASSETS:
        if not os.path.isfile(src):
            raise FileNotFoundError(f'缺少发布资源: {src}')
        shutil.copy2(src, DIST_DIR)

    with open(os.path.join(DIST_DIR, '使用说明.txt'), 'w', encoding='utf-8') as f:
        f.write(_usage_text(version))

    data_dir = os.path.join(DIST_DIR, 'data')
    if os.path.isdir(data_dir):
        for name in os.listdir(data_dir):
            path = os.path.join(data_dir, name)
            if os.path.isfile(path):
                os.remove(path)


def _zip_release(app_name: str, version: str) -> str:
    os.makedirs(RELEASE_DIR, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d')
    zip_name = f'CursorPoolAssistant-v{version}-win64-{stamp}.zip'
    zip_path = os.path.join(RELEASE_DIR, zip_name)
    if os.path.exists(zip_path):
        os.remove(zip_path)

    folder_name = f'CursorPoolAssistant-v{version}'
    with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for base, _dirs, files in os.walk(DIST_DIR):
            for filename in files:
                full_path = os.path.join(base, filename)
                rel_path = os.path.relpath(full_path, DIST_DIR)
                arcname = os.path.join(folder_name, rel_path)
                zf.write(full_path, arcname)
    return zip_path


def main() -> int:
    parser = argparse.ArgumentParser(description='Package Windows release zip')
    parser.add_argument('--rebuild', action='store_true', help='Run build.bat before packaging')
    args = parser.parse_args()

    app_name, version = _load_version()
    if args.rebuild or not os.path.isfile(os.path.join(DIST_DIR, 'CursorPoolAssistant.exe')):
        print('Building executable...')
        _run_build()

    print('Staging release files...')
    _stage_release_files(version)

    print('Creating zip archive...')
    zip_path = _zip_release(app_name, version)
    size_mb = os.path.getsize(zip_path) / (1024 * 1024)
    print(f'Done: {zip_path}')
    print(f'Size: {size_mb:.1f} MB')
    print('Send this zip to other users. They only need to extract and run 启动.bat')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
