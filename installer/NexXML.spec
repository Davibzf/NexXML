# -*- mode: python ; coding: utf-8 -*-
# Gera dist/NexXML (pasta) com o driver do Playwright incluído.
# O navegador não vai junto: o NexXML usa o Chrome ou o Edge já instalados.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
datas = [(str(ROOT / "nexxml" / "assets"), "nexxml/assets")]
datas += collect_data_files("playwright", subdir="driver")
hiddenimports = collect_submodules("playwright") + collect_submodules("openpyxl")

a = Analysis(
    [str(ROOT / "installer" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["PIL", "numpy", "pandas", "pytest", "fontTools"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NexXML",
    console=False,
    icon=str(ROOT / "nexxml" / "assets" / "nexxml.ico"),
    version=str(ROOT / "build" / "version_info.txt"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="NexXML")
