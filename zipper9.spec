# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

# CustomTkinter 데이터 파일 수집
datas = collect_data_files('customtkinter')

# 런타임 필수 바이너리 및 서명된 MSIX 패키지 선별 번들링 (인증서 개인키 .pfx 및 빌드 스크립트 제외)
for _sub in ('7z', 'lz4', 'zstd', 'unalz'):
    _sub_dir = os.path.abspath(os.path.join('tools', _sub))
    if os.path.exists(_sub_dir):
        datas.append((_sub_dir, os.path.join('tools', _sub)))

_msix_path = os.path.abspath(os.path.join('tools', 'zipper9_shell.msix'))
if os.path.isfile(_msix_path):
    datas.append((_msix_path, 'tools'))

assets_dir = os.path.abspath('assets')
if os.path.exists(assets_dir):
    datas.append((assets_dir, 'assets'))

# hidden imports
hiddenimports = [
    'customtkinter',
    'windnd',
    'darkdetect',
    'winreg',
    'ctypes',
    'multiprocessing',
    'zipper9_ui',
    'zipper9_ui.app',
    'zipper9_ui.about_dialog',
    'zipper9_ui.tooltip',
    'zipper9_ui.bridge',
    'zipper9_ui.bridge.worker',
    'zipper9_ui.bridge.context_menu',
    'zipper9_ui.bridge.file_association',
    'zipper9_ui.bridge.instant_ops',
    'zipper9_ui.bridge.settings',
    'zipper9_ui.bridge.i18n',
    'pycdlib',
]
hiddenimports += collect_submodules('customtkinter')
hiddenimports += collect_submodules('zipper9_ui')
hiddenimports += collect_submodules('pycdlib')

root_dir = os.path.abspath('.')

a = Analysis(
    ['main.py'],
    pathex=[root_dir],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='zipper9',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
