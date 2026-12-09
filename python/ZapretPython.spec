# -*- mode: python ; coding: utf-8 -*-

# Web-интерфейс лежит отдельными файлами — кладём папку внутрь exe.
# pywebview выбирает платформу в рантайме, поэтому его подмодули перечислены явно.

a = Analysis(
    ['app.py'],
    pathex=['.'],
    binaries=[],
    datas=[('webui', 'webui')],
    hiddenimports=[
        'pystray._win32',
        'PIL.Image',
        'webview.platforms.winforms',
        'webview.platforms.edgechromium',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ZapretPython',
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
)
