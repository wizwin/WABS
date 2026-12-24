# -*- mode: python ; coding: utf-8 -*-
import os
import sys

# Determine the artifact name dynamically if specified via environment variable.
# This allows building cross-platform (e.g. WABS-Linux on Ubuntu, WABS-RaspberryPi on ARM)
# using the same spec file configuration.
artifact_name = os.environ.get('WABS_ARTIFACT_NAME', 'WABS-Windows.exe' if sys.platform.startswith('win') else 'WABS-Linux')

# Locate rapidocr_onnxruntime config.yaml dynamically
rapidocr_datas = []
try:
    import rapidocr_onnxruntime
    rapidocr_dir = os.path.dirname(rapidocr_onnxruntime.__file__)
    config_path = os.path.join(rapidocr_dir, 'config.yaml')
    if os.path.exists(config_path):
        rapidocr_datas = [(config_path, 'rapidocr_onnxruntime')]
except ImportError:
    pass

# Collect pymupdf resource files (e.g. pymupdf.layout ONNX/YAML configs in newer releases)
pymupdf_datas = []
try:
    from PyInstaller.utils.hooks import collect_data_files
    pymupdf_datas = collect_data_files('pymupdf')
except Exception:
    pass

a = Analysis(
    ['run.py'],
    pathex=['.', 'backend'],
    binaries=[],
    datas=[('frontend/dist', 'frontend/dist'), ('backend/*.onnx', 'backend'), ('backend/*.txt', 'backend')] + rapidocr_datas + pymupdf_datas,
    hiddenimports=[
        'rapidocr_onnxruntime',
        'rapidocr_onnxruntime.utils',
        'rapidocr_onnxruntime.rapid_ocr_api',
        'rapidocr_onnxruntime.ch_ppocr_v3_det',
        'rapidocr_onnxruntime.ch_ppocr_v3_rec',
        'rapidocr_onnxruntime.ch_ppocr_v2_cls',
        'multipart',
        'backend.app.routes.auth',
        'backend.app.routes.documents',
        'backend.app.routes.files',
        'backend.app.routes.indexer',
        'backend.app.routes.people',
        'backend.app.routes.search',
        'backend.app.routes.stats',
        'backend.app.routes.system',
        'backend.app.routes.tags',
        'backend.app.routes.virtual_folders',
        'backend.app.utils.search_engine',
        'backend.app.utils.security',
        'backend.app.utils.indexer',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # We exclude pyarrow and tzdata to save substantial package space:
    # 1. pyarrow: Not used in WABS, but transitively detected and bundled (5.4MB).
    # 2. tzdata: Python's zoneinfo timezone database, unused by WABS's local/naive time (2.5MB).
    excludes=['pyarrow', 'tzdata', 'tensorflow', 'torch', 'tensorboard'],
    noarchive=False,
    optimize=0,
)

# Post-processing filters to strip out dependencies that PyInstaller hooks still try to inject:
# 1. Tcl/Tk's internal tzdata: Pulled in by the tkinter hook, unused by WABS (3.0MB).
# 2. Python's tzdata: Any leftover data files/folders.
# 3. pyarrow: Any lingering pyarrow binaries or data.
a.datas = [d for d in a.datas if 'tzdata' not in str(d[0]).lower() and 'tzdata' not in str(d[1]).lower() and 'pyarrow' not in str(d[0]).lower() and 'pyarrow' not in str(d[1]).lower()]
a.binaries = [b for b in a.binaries if 'pyarrow' not in str(b[0]).lower() and 'pyarrow' not in str(b[1]).lower()]

# Exclude conflicting system and GUI libraries on Linux to resolve dynamic loader/symbol mismatch errors (e.g. fontconfig/glib conflicts)
if sys.platform.startswith('linux') or sys.platform.startswith('freebsd'):
    excluded_linux_libs = {
        'libfontconfig.so',
        'libfreetype.so',
        'libharfbuzz.so',
        'libglib-2.0.so',
        'libgobject-2.0.so',
        'libgio-2.0.so',
        'libgmodule-2.0.so',
        'libgthread-2.0.so',
        'libdrm.so',
        'libxcb.so',
        'libX11.so',
        'libpng16.so',
        'libz.so'
    }
    a.binaries = [
        b for b in a.binaries 
        if not any(lib in os.path.basename(b[0]).lower() for lib in excluded_linux_libs)
    ]

pyz = PYZ(a.pure)

# On Windows, set the application icon if present.
icon_file = 'icon.ico' if (sys.platform.startswith('win') and os.path.exists('icon.ico')) else None

# On Windows, embed version info, app name, and short description into EXE properties.
win_version_info = None
if sys.platform.startswith('win'):
    import re
    from PyInstaller.utils.win32.versioninfo import (
        VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct
    )

    app_version = '1.0.0'
    version_file = os.path.join('backend', 'app', 'version.py')
    if os.path.exists(version_file):
        with open(version_file, 'r', encoding='utf-8') as vf:
            m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', vf.read())
            if m:
                app_version = m.group(1)

    numeric_parts = [int(p) for p in re.findall(r'\d+', app_version)[:4]]
    while len(numeric_parts) < 4:
        numeric_parts.append(0)
    version_tuple = tuple(numeric_parts)

    win_version_info = VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=version_tuple,
            prodvers=version_tuple,
            mask=0x3f,
            flags=0x0,
            OS=0x40004,
            fileType=0x1,
            subtype=0x0,
            date=(0, 0),
        ),
        kids=[
            StringFileInfo([
                StringTable(
                    '040904B0',
                    [
                        StringStruct('CompanyName', 'Winny Mathew Kurian (WiZarD)'),
                        StringStruct('FileDescription', 'WABS - Offline archival search and backup manager'),
                        StringStruct('FileVersion', app_version),
                        StringStruct('InternalName', 'WABS'),
                        StringStruct('LegalCopyright', 'Copyright (c) 2026 Winny Mathew Kurian (WiZarD)'),
                        StringStruct('OriginalFilename', artifact_name),
                        StringStruct('ProductName', "WABS (WiZarD's Archival and Backup Search)"),
                        StringStruct('ProductVersion', app_version),
                    ],
                )
            ]),
            VarFileInfo([VarStruct('Translation', [1033, 1200])]),
        ],
    )

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=artifact_name,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_file,
    version=win_version_info,
)
