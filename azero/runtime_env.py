"""DLLs propias del paquete congelado (Windows).

En un onedir de PyInstaller todo cuelga de ``_internal``: los modulos Qt y
los redistribuibles de VC++ (MSVCP140, VCRUNTIME140...) viven en
``PyQt6/Qt6/bin``. Registrar esas carpetas **antes** de importar PyQt6
hace que el cargador de Windows use siempre las copias del paquete y no
dependa de que el equipo tenga instalado el "Visual C++ Redistributable".

Ademas, si el equipo no tiene el componente de color de Windows
(``ColorAdapterClient.dll``, ausente en imagenes LTSC recortadas), se
registra ``compat/`` con el shim del paquete: sin el, ``mscms.dll`` no
carga y Qt aborta con "no Qt platform plugin could be initialized".

Fuera de un ejecutable congelado no hace nada: en desarrollo las DLLs las
resuelve el propio entorno virtual.
"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

_handles: list = []
_COMPAT_NAME = "ColorAdapterClient.dll"


def _frozen_bases() -> list[Path]:
    if not getattr(sys, "frozen", False):
        return []
    bases: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        bases.append(Path(meipass))
    exe_dir = Path(sys.executable).resolve().parent
    bases += [exe_dir / "_internal", exe_dir]
    return bases


def _system_has_compat() -> bool:
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    return (root / "System32" / _COMPAT_NAME).is_file()


def candidate_dirs() -> list[Path]:
    """Carpetas del paquete donde pueden vivir DLLs (solo si esta congelado)."""
    found: list[Path] = []
    for base in _frozen_bases():
        for relative in ("", "PyQt6/Qt6/bin"):
            folder = base / relative
            if folder.is_dir() and folder not in found:
                found.append(folder)
    return found


def compat_dirs() -> list[Path]:
    """Carpetas con el shim ICM, solo si el SO no lo tiene."""
    if _system_has_compat():
        return []
    candidates = [base / "compat" for base in _frozen_bases()]
    if not getattr(sys, "frozen", False):
        # En desarrollo el shim vive en ``build/icm`` (lo genera
        # tools/build_icm_shim.py), asi que tambien sirve sin empaquetar.
        root = Path(__file__).resolve().parent.parent
        candidates.append(root / "build" / "icm")
    found: list[Path] = []
    for folder in candidates:
        if folder.is_dir() and (folder / _COMPAT_NAME).is_file() \
                and folder not in found:
            found.append(folder)
    return found


def load_compat_shim() -> Path | None:
    """Carga el shim ICM en el proceso y devuelve su carpeta.

    No basta con ``os.add_dll_directory``: Qt carga los plugins con
    LOAD_WITH_ALTERED_SEARCH_PATH, y en esa cadena
    (qwindows.dll -> mscms.dll -> ColorAdapterClient.dll) Windows no
    consulta los directorios anadidos, asi que mscms no encuentra su
    dependencia y Qt aborta. Con el shim ya cargado, la dependencia se
    resuelve por nombre desde el propio proceso.
    """
    if not hasattr(ctypes, "WinDLL"):
        return None
    for folder in compat_dirs():
        try:
            ctypes.WinDLL(str((folder / _COMPAT_NAME).resolve()))
        except OSError:
            continue
        return folder
    return None


def configure() -> list[Path]:
    """Registra las carpetas de DLL del paquete. Devuelve las usadas.

    Es idempotente: si el sistema no expone ``os.add_dll_directory`` o una
    carpeta ya no existe, simplemente se ignora.
    """
    if not hasattr(os, "add_dll_directory"):
        return []
    load_compat_shim()  # debe ser antes de que Qt cargue sus plugins
    registered: list[Path] = []
    for folder in candidate_dirs() + compat_dirs():
        try:
            _handles.append(os.add_dll_directory(str(folder)))
        except OSError:
            continue
        registered.append(folder)
    return registered
