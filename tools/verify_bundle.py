"""Verifica que dist/AZeroCraft sea autocontenido.

Se ejecuta al final del build (build.ps1 y CI) y devuelve codigo 1 si el
paquete depende de algo que no viaja con el:

  * modulos Qt y plugins obligatorios (plataforma, estilo, imagenes, TLS);
  * redistribuibles de VC++ (MSVCP140/VCRUNTIME140) dentro del paquete;
  * dependencias de las DLL empaquetadas que pertenecen a nuestra pila
    (Qt, VC++, OpenSSL, Python) y que no estan incluidas.

No necesita dependencias externas: lee la tabla de importaciones PE con
``struct``.
"""

from __future__ import annotations

import ctypes
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist" / "AZeroCraft"

REQUIRED_MODULES = ("Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll",
                    "Qt6Network.dll")
REQUIRED_PLUGINS = (
    "platforms/qwindows.dll",
    "platforms/qoffscreen.dll",
    "styles/qmodernwindowsstyle.dll",
    "imageformats/qico.dll",
    "imageformats/qjpeg.dll",
    "tls/qschannelbackend.dll",
)
REQUIRED_RUNTIME = ("MSVCP140.dll", "VCRUNTIME140.dll", "VCRUNTIME140_1.dll")
COMPAT_SHIM = "ColorAdapterClient.dll"
# Si una dependencia empieza por estos prefijos debe venir en el paquete.
CRITICAL_PREFIXES = ("qt6", "msvcp", "vcruntime", "concrt", "libcrypto",
                     "libssl", "python3")


def pe_imports(path: Path) -> list[str]:
    """Nombres de las DLL importadas por un PE (exe o dll)."""
    try:
        data = path.read_bytes()
    except OSError:
        return []
    if len(data) < 0x40 or data[:2] != b"MZ":
        return []
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_offset:pe_offset + 4] != b"PE\0\0":
        return []
    coff = pe_offset + 4
    sections_count = struct.unpack_from("<H", data, coff + 2)[0]
    optional_size = struct.unpack_from("<H", data, coff + 16)[0]
    optional = coff + 20
    magic = struct.unpack_from("<H", data, optional)[0]
    if magic == 0x20B:        # PE32+ (64 bits)
        directories = optional + 112
    elif magic == 0x10B:      # PE32 (32 bits)
        directories = optional + 96
    else:
        return []
    import_rva = struct.unpack_from("<I", data, directories + 8)[0]
    if not import_rva:
        return []

    sections = []
    header = optional + optional_size
    for index in range(sections_count):
        entry = header + index * 40
        virtual_size, virtual_address, raw_size, raw_pointer = (
            struct.unpack_from("<IIII", data, entry + 8))
        sections.append((virtual_address, max(virtual_size, raw_size),
                         raw_pointer))

    def to_offset(rva: int) -> int | None:
        for address, size, raw in sections:
            if address <= rva < address + size:
                return raw + (rva - address)
        return None

    offset = to_offset(import_rva)
    if offset is None:
        return []
    names: list[str] = []
    while True:
        entry = data[offset:offset + 20]
        if len(entry) < 20 or not any(entry):
            break
        name_rva = struct.unpack_from("<I", entry, 12)[0]
        if not name_rva:
            break
        name_offset = to_offset(name_rva)
        if name_offset is None:
            break
        end = data.find(b"\0", name_offset)
        if end < 0:
            break
        names.append(data[name_offset:end].decode("ascii", "replace"))
        offset += 20
    return names


def _bundle_index(dist: Path) -> dict[str, Path]:
    index: dict[str, Path] = {}
    for pattern in ("*.dll", "*.exe", "*.pyd"):
        for item in dist.rglob(pattern):
            index.setdefault(item.name.lower(), item)
    return index


def main() -> int:
    if not DIST.is_dir():
        print(f"[verify] no existe {DIST}; compila con build.ps1 primero")
        return 1

    errors: list[str] = []
    index = _bundle_index(DIST)

    for name in REQUIRED_MODULES:
        if name.lower() not in index:
            errors.append(f"falta el modulo Qt {name}")
    for name in REQUIRED_RUNTIME:
        if name.lower() not in index:
            errors.append(f"falta el redistribuible de VC++ {name}")

    plugin_root = next((item for item in DIST.rglob("platforms")
                        if item.is_dir()), None)
    if plugin_root is None:
        errors.append("no existe la carpeta de plugins platforms/")
    else:
        base = plugin_root.parent
        for relative in REQUIRED_PLUGINS:
            if not (base / relative).is_file():
                errors.append(f"falta el plugin {relative}")

    compat = next((item for item in DIST.rglob("compat") if item.is_dir()),
                  None)
    if compat is None or not (compat / COMPAT_SHIM).is_file():
        errors.append(f"falta compat/{COMPAT_SHIM} (shim ICM para LTSC)")
    # Cada DLL de compat/ debe cargar de verdad: si falta una dependencia,
    # el arranque fallaria en el equipo destino y no aqui.
    if compat is not None and hasattr(ctypes, "WinDLL"):
        for dll in sorted(compat.glob("*.dll")):
            try:
                ctypes.WinDLL(str(dll.resolve()))
            except OSError as error:
                errors.append(
                    f"compat/{dll.name} no carga en este equipo: {error}. "
                    "Copia sus dependencias en packaging/compat/")
        extras = sorted(item.name for item in compat.glob("*.dll"))
        if len(extras) > 1:
            print("[verify] DLLs de compatibilidad: " + ", ".join(extras))

    # Ninguna DLL debe viajar dos veces: copia redundante, paquete mas
    # grande y riesgo de cargar la equivocada.
    seen: dict[str, Path] = {}
    for item in DIST.rglob("*.dll"):
        key = item.name.lower()
        if key in seen:
            errors.append(
                f"{item.name} esta duplicada: "
                f"{seen[key].relative_to(DIST)} y "
                f"{item.relative_to(DIST)}")
        else:
            seen[key] = item

    checked = 0
    for name in sorted({item.name for item in index.values()}):
        path = index[name.lower()]
        for dependency in pe_imports(path):
            checked += 1
            key = dependency.lower()
            if key in index:
                continue
            if key.startswith(CRITICAL_PREFIXES):
                errors.append(f"{name} necesita {dependency} y no va en el "
                              "paquete; copia esa DLL en packaging/compat/ "
                              "o anade la al spec")

    dll_count = sum(1 for _item in DIST.rglob("*.dll"))
    print(f"[verify] {DIST}")
    print(f"[verify] {dll_count} DLLs · {checked} importaciones revisadas")
    runtime_hits = ", ".join(sorted(
        name for name in index if name.startswith(("msvcp140", "vcruntime140"))))
    if runtime_hits:
        print(f"[verify] runtime VC++ incluido: {runtime_hits}")
    for error in sorted(set(errors)):
        print(f"[verify] ERROR: {error}")
    if errors:
        print("[verify] el paquete depende de elementos externos; build "
              "rechazado")
        return 1
    print("[verify] OK: el paquete es autocontenido")
    return 0


if __name__ == "__main__":
    sys.exit(main())
