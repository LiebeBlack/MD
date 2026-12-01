"""DLLs propias del paquete (Windows).

En un onedir de PyInstaller todo cuelga de ``_internal``: los modulos Qt y
los redistribuibles de VC++ (MSVCP140, VCRUNTIME140...) viven en
``PyQt6/Qt6/bin``. Registrar esas carpetas **antes** de importar PyQt6
hace que el cargador de Windows use siempre las copias del paquete y no
dependa de que el equipo tenga instalado el "Visual C++ Redistributable".

La carpeta ``compat/`` es el comodin para cualquier DLL que falte en un
Windows recortado (LTSC, imagenes sin componentes opcionales):

* ``ColorAdapterClient.dll``: shim del componente de color. Sin el,
  ``mscms.dll`` no carga y Qt aborta con "no Qt platform plugin could be
  initialized". Solo se carga si el sistema no trae el suyo.
* Cualquier otra ``*.dll`` que se copie a ``packaging/compat/`` viaja al
  paquete y se precarga al arrancar.

La precarga es imprescindible: Qt carga sus plugins con
LOAD_WITH_ALTERED_SEARCH_PATH, y en esa cadena Windows no consulta los
directorios anadidos con ``os.add_dll_directory``, asi que las
dependencias solo se resuelven si ya estan cargadas en el proceso.
"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

_handles: list = []
_loaded: list[str] = []
ICM_NAME = "ColorAdapterClient.dll"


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


def _system_has_icm() -> bool:
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    return (root / "System32" / ICM_NAME).is_file()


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
    """Carpetas ``compat/`` con DLLs que el sistema puede no tener."""
    candidates = [base / "compat" for base in _frozen_bases()]
    if not getattr(sys, "frozen", False):
        # En desarrollo: el shim que genera el build y las DLL que anada
        # el usuario a mano.
        root = Path(__file__).resolve().parent.parent
        candidates += [root / "build" / "icm", root / "packaging" / "compat"]
    found: list[Path] = []
    for folder in candidates:
        if not folder.is_dir():
            continue
        if not any(folder.glob("*.dll")):
            continue
        if folder not in found:
            found.append(folder)
    return found


def _load(path: Path) -> bool:
    try:
        ctypes.WinDLL(str(path.resolve()))
    except OSError:
        return False
    if path.name not in _loaded:
        _loaded.append(path.name)
    return True


def load_compat_dlls() -> list[str]:
    """Precarga las DLL de ``compat/``. Devuelve los nombres cargados.

    El shim ICM va primero (``mscms.dll`` lo necesita para cargar) y el
    resto se reintenta varias veces para respetar el orden de dependencias
    sin tener que declararlo.
    """
    if not hasattr(ctypes, "WinDLL"):
        return []
    pending: list[Path] = []
    for folder in compat_dirs():
        for dll in sorted(folder.glob("*.dll")):
            if (dll.name.lower() == ICM_NAME.lower()
                    and _system_has_icm()):
                continue
            if dll not in pending:
                pending.append(dll)
    pending.sort(key=lambda item: 0 if item.name.lower() == ICM_NAME.lower()
                 else 1)
    remaining = pending
    for _ in range(3):
        remaining = [dll for dll in remaining if not _load(dll)]
        if not remaining:
            break
    return list(_loaded)


def configure() -> list[Path]:
    """Registra las carpetas de DLL del paquete. Devuelve las usadas.

    Es idempotente: si el sistema no expone ``os.add_dll_directory`` o una
    carpeta ya no existe, simplemente se ignora.
    """
    if not hasattr(os, "add_dll_directory"):
        return []
    load_compat_dlls()  # debe ser antes de que Qt cargue sus plugins
    registered: list[Path] = []
    for folder in candidate_dirs() + compat_dirs():
        try:
            _handles.append(os.add_dll_directory(str(folder)))
        except OSError:
            continue
        registered.append(folder)
    return registered
