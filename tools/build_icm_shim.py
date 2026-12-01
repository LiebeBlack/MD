"""Compila el shim ColorAdapterClient.dll (compatibilidad ICM).

Se ejecuta antes de PyInstaller; el .spec lo empaqueta en
``_internal/compat/``. En un Windows normal ese shim nunca se carga
(``azero/runtime_env.py`` solo registra la carpeta si el equipo no tiene
``%SystemRoot%\\System32\\ColorAdapterClient.dll``).

Compiladores aceptados, en orden: ``clang`` del PATH, el LLVM que trae
Visual Studio, ``clang-cl`` o ``cl.exe`` de MSVC. El DLL se genera sin
CRT (``/NOENTRY``), por lo que no depende de nada.

Uso:
    python tools/build_icm_shim.py [--output build/icm/ColorAdapterClient.dll]
"""

from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "packaging" / "icm_shim" / "coloradapterclient.c"
DEFINITION = ROOT / "packaging" / "icm_shim" / "coloradapterclient.def"
DEFAULT_OUTPUT = ROOT / "build" / "icm" / "ColorAdapterClient.dll"

EXPORTS = (
    "ModernColorGetGDILutFromHDC",
    "ModernColorSetGDILut",
    "ModernColorSetGDILutFromHDC",
    "ModernColorSetLut",
    "ModernColorSetMatrix",
)

_VS_GLOBS = (
    "Microsoft Visual Studio/*/*/VC/Tools/Llvm/x64/bin/clang.exe",
    "Microsoft Visual Studio/*/*/VC/Tools/Llvm/bin/clang.exe",
    "Microsoft Visual Studio/*/*/VC/Tools/MSVC/*/bin/Hostx64/x64/cl.exe",
)


def _visual_studio_tools() -> list[str]:
    found: list[str] = []
    for base in (os.environ.get("ProgramFiles"),
                 os.environ.get("ProgramFiles(x86)")):
        if not base:
            continue
        for pattern in _VS_GLOBS:
            found.extend(str(item) for item in
                         sorted(Path(base).glob(pattern), reverse=True))
    return found


def find_compiler() -> tuple[str, str]:
    """Devuelve (tipo, ruta) con tipo ``clang`` o ``cl``."""
    for name in ("clang",):
        path = shutil.which(name)
        if path:
            return "clang", path
    for candidate in _visual_studio_tools():
        if candidate.lower().endswith("clang.exe"):
            return "clang", candidate
    for name in ("clang-cl",):
        path = shutil.which(name)
        if path:
            return "clang", path
    for candidate in _visual_studio_tools():
        if candidate.lower().endswith("cl.exe"):
            return "cl", candidate
    path = shutil.which("cl")
    if path:
        return "cl", path
    raise SystemExit(
        "No se encontro compilador para el shim ICM.\n"
        "Instala 'LLVM/clang' (viene con Visual Studio: componente "
        "'C++ Clang tools for Windows') o compila en el CI.")


def _run(command: list[str]) -> None:
    print("[shim]", " ".join(command))
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode != 0:
        sys.stderr.write(completed.stdout)
        sys.stderr.write(completed.stderr)
        raise SystemExit(f"Fallo al compilar el shim (exit "
                         f"{completed.returncode})")


def build(output: Path) -> Path:
    if not SOURCE.is_file() or not DEFINITION.is_file():
        raise SystemExit(f"Faltan las fuentes del shim en {SOURCE.parent}")
    output.parent.mkdir(parents=True, exist_ok=True)
    kind, compiler = find_compiler()

    if kind == "clang":
        command = [
            compiler, "--target=x86_64-pc-windows-msvc", "-shared",
            "-nostdlib", "-fuse-ld=lld", "-O1", "-Wl,/NOENTRY",
            "-Wl,/MACHINE:X64", f"-Wl,/DEF:{DEFINITION}",
            "-o", str(output), str(SOURCE),
        ]
        _run(command)
    else:
        obj = output.with_suffix(".obj")
        _run([compiler, "/nologo", "/c", "/O2", "/GS-", "/Zl",
              f"/Fo:{obj}", str(SOURCE)])
        linker = shutil.which("link") or str(
            Path(compiler).with_name("link.exe"))
        _run([linker, "/NOLOGO", "/DLL", "/NOENTRY", "/MACHINE:X64",
              f"/DEF:{DEFINITION}", f"/OUT:{output}", str(obj)])
        obj.unlink(missing_ok=True)

    verify(output)
    size = output.stat().st_size
    print(f"[shim] OK: {output} ({size} bytes, compilado con "
          f"{Path(compiler).name})")
    return output


def verify(path: Path) -> None:
    """El DLL debe cargar y exportar las cinco funciones de mscms."""
    if not path.is_file() or path.stat().st_size < 512:
        raise SystemExit("El shim generado esta vacio o no existe")
    try:
        library = ctypes.WinDLL(str(path))
    except OSError as error:
        raise SystemExit(f"El shim no carga: {error}") from error
    missing = [name for name in EXPORTS if not hasattr(library, name)]
    if missing:
        raise SystemExit("El shim no exporta: " + ", ".join(missing))
    for name in EXPORTS:
        result = getattr(library, name)(None, None)
        if result != 0:
            raise SystemExit(f"{name} devolvio {result}; se esperaba 0")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    arguments = parser.parse_args()
    build(arguments.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
