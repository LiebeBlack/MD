# -*- mode: python ; coding: utf-8 -*-
"""Spec de PyInstaller para AZeroCraft Launcher (onedir, sin consola)."""

import os
import sys
from pathlib import Path

import PyQt6

ROOT = Path(SPECPATH).resolve()
ICON = ROOT / "assets" / "azero.ico"

# La version del ejecutable se lee de azero/constants.py para que el
# binario nunca quede desincronizado de APP_VERSION.
import re

_const = (ROOT / "azero" / "constants.py").read_text(encoding="utf-8")
_match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', _const, re.M)
if not _match:
    raise SystemExit("No se encontro APP_VERSION en azero/constants.py")
VERSION = _match.group(1)
_VER_TUPLE = tuple(int(p) for p in VERSION.split("."))
while len(_VER_TUPLE) < 4:
    _VER_TUPLE += (0,)

from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo,
                                                 StringStruct, StringTable,
                                                 VarFileInfo, VarStruct,
                                                 VSVersionInfo)

block_cipher = None

# Metadatos del ejecutable (propiedades del archivo en Windows).
file_version = f"{VERSION}.0"
prod_version = VERSION
verinfo = VSVersionInfo(
    ffi=FixedFileInfo(
        filevers=_VER_TUPLE[:4], prodvers=_VER_TUPLE[:4],
        mask=0x3F, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
        date=(0, 0),
    ),
    kids=[
        StringFileInfo([StringTable(
            "040904B0",
            [StringStruct("CompanyName", "Liebe Black"),
             StringStruct("FileDescription", "AZeroCraft Launcher"),
             StringStruct("FileVersion", file_version),
             StringStruct("InternalName", "AZeroCraft"),
             StringStruct("LegalCopyright", "Copyright (C) 2026 Liebe Black"),
             StringStruct("OriginalFilename", "AZeroCraft.exe"),
             StringStruct("ProductName", "AZeroCraft Launcher"),
             StringStruct("ProductVersion", prod_version)])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "unittest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
# ------------------------------------------------------------ autocontenido
# El equipo destino puede ser un Windows LTSC recien instalado: sin el
# redistribuible de Visual C++ y con plugins de Qt que el hook no recoge.
# Todo lo que el launcher necesita viaja dentro de la carpeta; si algo no
# se puede reunir aqui, el build se detiene (nunca una degradacion callada).
_CRT_NAMES = ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
              "vcruntime140.dll", "vcruntime140_1.dll", "concrt140.dll")
_CRT_REQUIRED = {"msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"}
_QT_PLUGIN_GROUPS = ("platforms", "styles", "imageformats", "iconengines",
                     "generic", "tls", "networkinformation")


def _crt_search_roots():
    roots = []
    redist = os.environ.get("VCToolsRedistDir")
    if redist:
        roots.append(Path(redist))
    for base in (os.environ.get("ProgramFiles"),
                 os.environ.get("ProgramFiles(x86)")):
        if not base:
            continue
        roots.extend(sorted(Path(base).glob(
            "Microsoft Visual Studio/*/*/VC/Redist/MSVC/*/x64/"
            "Microsoft.VC*.CRT"), reverse=True))
    roots.append(Path(sys.base_prefix))
    roots.append(Path(os.environ.get("SystemRoot", r"C:\Windows"))
                 / "System32")
    return roots


def _crt_entries():
    found = {}
    for root in _crt_search_roots():
        for name in _CRT_NAMES:
            if name in found:
                continue
            candidate = root / name
            if candidate.is_file():
                found[name] = str(candidate)
    missing = sorted(_CRT_REQUIRED - set(found))
    if missing:
        raise SystemExit(
            "Faltan redistribuibles de VC++ en el equipo de build: "
            + ", ".join(missing)
            + ". Instala el 'Microsoft Visual C++ Redistributable (x64)' "
              "o compila en el CI (windows-latest ya lo trae).")
    return [(name, path, "BINARY") for name, path in sorted(found.items())]


def _qt_plugin_entries():
    base = Path(PyQt6.__file__).resolve().parent / "Qt6" / "plugins"
    entries = []
    for group in _QT_PLUGIN_GROUPS:
        folder = base / group
        if not folder.is_dir():
            continue
        for plugin in sorted(folder.glob("*.dll")):
            entries.append(("PyQt6\\Qt6\\plugins\\" + group + "\\"
                            + plugin.name, str(plugin), "BINARY"))
    return entries


def _merge_entries(entries):
    """Anade lo que falte sin duplicar por destino NI por nombre de archivo.

    PyInstaller ya deja VCRUNTIME140*.dll junto a los modulos Qt; meter otra
    copia en _internal solo engorda el paquete y puede cargar la equivocada.
    """
    known_paths = {dest.replace("\\", "/").lower()
                   for dest, _src, _kind in a.binaries}
    known_names = {Path(dest).name.lower()
                   for dest, _src, _kind in a.binaries}
    added = 0
    for dest, src, kind in entries:
        key = dest.replace("\\", "/").lower()
        name = Path(dest).name.lower()
        if key in known_paths or name in known_names:
            continue
        a.binaries.append((dest, src, kind))
        known_paths.add(key)
        known_names.add(name)
        added += 1
    return added


# DLLs de compatibilidad: el shim ICM generado por tools/build_icm_shim.py
# y cualquier otra *.dll que el usuario deje en packaging/compat/. Viajan a
# _internal/compat y se precargan en el arranque (azero/runtime_env.py).
_SHIM = ROOT / "build" / "icm" / "ColorAdapterClient.dll"
_COMPAT_DIR = ROOT / "packaging" / "compat"


def _compat_entries():
    entries = []
    if _SHIM.is_file():
        entries.append(("compat\\ColorAdapterClient.dll", str(_SHIM),
                        "BINARY"))
    else:
        print("[spec] AVISO: falta el shim ICM; ejecuta "
              "tools/build_icm_shim.py antes de PyInstaller")
    if _COMPAT_DIR.is_dir():
        extra = sorted(_COMPAT_DIR.glob("*.dll"))
        for dll in extra:
            if dll.name.lower() == "coloradapterclient.dll" \
                    and _SHIM.is_file():
                continue
            entries.append(("compat\\" + dll.name, str(dll), "BINARY"))
        if extra:
            print("[spec] DLLs de compatibilidad: "
                  + ", ".join(item.name for item in extra))
    return entries


def _dedupe_binaries():
    """Deja una sola copia de cada DLL en el paquete.

    PyInstaller puede acabar con la misma DLL en _internal y en
    PyQt6\\Qt6\\bin (p. ej. VCRUNTIME140). Se conserva la copia que ya
    vive junto a los modulos Qt y se descarta la redundante.
    """
    kept: dict[str, tuple] = {}
    order: list[str] = []
    removed = 0
    for entry in a.binaries:
        dest = entry[0]
        if not dest.lower().endswith(".dll"):
            key = "path:" + dest.lower()
            kept[key] = entry
            order.append(key)
            continue
        key = Path(dest).name.lower()
        current = kept.get(key)
        if current is None:
            kept[key] = entry
            order.append(key)
            continue
        removed += 1
        current_norm = current[0].replace("\\", "/").lower()
        new_norm = dest.replace("\\", "/").lower()
        if "qt6/bin" in new_norm and "qt6/bin" not in current_norm:
            kept[key] = entry
    a.binaries[:] = [kept[key] for key in order]
    return removed


print("[spec] entradas autocontenidas anadidas:",
      _merge_entries(_crt_entries() + _qt_plugin_entries()
                     + _compat_entries()))
print("[spec] DLLs duplicadas eliminadas:", _dedupe_binaries())

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AZeroCraft",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON) if ICON.exists() else None,
    version=verinfo,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AZeroCraft",
)
