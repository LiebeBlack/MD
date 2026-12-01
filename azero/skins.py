"""Skins de personaje: validación, biblioteca local y API de Mojang.

Este módulo no importa Qt: el PNG se inspecciona por su cabecera y se
envía tal cual a Minecraft Services, de modo que la lógica se puede
probar sin arrancar la interfaz.
"""

from __future__ import annotations

import json
import shutil
import urllib.error
import urllib.request
import uuid as _uuid
import zipfile
from pathlib import Path

from . import paths
from .constants import USER_AGENT

MODEL_CLASSIC = "classic"
MODEL_SLIM = "slim"
MODELS = {
    MODEL_CLASSIC: "Clásico (brazos de 4 px)",
    MODEL_SLIM: "Slim (brazos de 3 px)",
}
SIZE_MODERN = (64, 64)
SIZE_LEGACY = (64, 32)
VALID_SIZES = (SIZE_MODERN, SIZE_LEGACY)

PROFILE_URL = "https://api.minecraftservices.com/minecraft/profile"
SKIN_URL = "https://api.minecraftservices.com/minecraft/profile/skins"

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class SkinError(RuntimeError):
    """Error de skin con un mensaje listo para mostrar al usuario."""


# ----------------------------------------------------------------- archivos
def png_size(data: bytes) -> tuple[int, int]:
    """Ancho y alto leídos de la cabecera IHDR (sin decodificar la imagen)."""
    if len(data) < 24 or data[:8] != _PNG_MAGIC or data[12:16] != b"IHDR":
        raise SkinError("El archivo no es un PNG válido.")
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    if width <= 0 or height <= 0:
        raise SkinError("La imagen no tiene un tamaño válido.")
    return width, height


def validate(data: bytes) -> tuple[int, int]:
    """Tamaño de la skin, o SkinError si no sirve para Minecraft."""
    size = png_size(data)
    if size not in VALID_SIZES:
        raise SkinError(
            "La skin debe medir 64x64 (moderna) o 64x32 (clásica); "
            f"esta mide {size[0]}x{size[1]}.")
    return size


def is_legacy(size: tuple[int, int]) -> bool:
    return tuple(size) == SIZE_LEGACY


def read_file(path: Path | str) -> tuple[bytes, tuple[int, int]]:
    """Contenido del PNG y su tamano, validando el formato."""
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        raise SkinError(f"No se pudo leer el archivo: {error}") from error
    return data, validate(data)


def size_label(size: tuple[int, int]) -> str:
    return f"{size[0]}x{size[1]}"


# ---------------------------------------------------------------- biblioteca
def library_dir() -> Path:
    paths.ensure_dirs()
    paths.SKINS_DIR.mkdir(parents=True, exist_ok=True)
    return paths.SKINS_DIR


def library_entries() -> list[Path]:
    """Skins guardadas en la biblioteca, de la más reciente a la más vieja."""
    folder = library_dir()
    files = [item for item in folder.glob("*.png") if item.is_file()]
    return sorted(files, key=lambda item: item.stat().st_mtime,
                  reverse=True)


def _safe_name(name: str) -> str:
    cleaned = "".join(
        char for char in (name or "")
        if char.isalnum() or char in " -_")
    cleaned = " ".join(cleaned.split()).strip(" -")
    return cleaned or "skin"


def save_to_library(data: bytes, name: str) -> Path:
    """Guarda una copia validada en la biblioteca sin sobrescribir nada."""
    validate(data)
    folder = library_dir()
    base = _safe_name(name)
    target = folder / f"{base}.png"
    counter = 2
    while target.exists():
        if target.read_bytes() == data:
            return target
        target = folder / f"{base} {counter}.png"
        counter += 1
    try:
        target.write_bytes(data)
    except OSError as error:
        raise SkinError(f"No se pudo guardar la skin: {error}") from error
    return target


def delete_from_library(path: Path | str) -> None:
    try:
        Path(path).unlink()
    except OSError as error:
        raise SkinError(f"No se pudo eliminar la skin: {error}") from error


# -------------------------------------------------------------------- HTTP
def _http_message(error: urllib.error.HTTPError) -> str:
    status = error.code
    detail = ""
    try:
        payload = json.loads(error.read().decode("utf-8"))
        detail = str(payload.get("errorMessage")
                     or payload.get("error")
                     or payload.get("message") or "").strip()
    except Exception:  # noqa: BLE001 - el cuerpo puede no ser JSON
        detail = ""
    if status == 401:
        base = ("La sesión de Minecraft expiró. Vuelve a iniciar sesión "
                "en la pestaña Cuenta.")
    elif status == 403:
        base = ("Esta cuenta no tiene permiso para cambiar la skin: "
                "necesita Minecraft Java Edition.")
    elif status == 400:
        base = "Minecraft Services rechazó la skin."
    elif status == 429:
        base = "Demasiadas solicitudes a Minecraft Services. Espera un poco."
    else:
        base = f"Minecraft Services respondió HTTP {status}."
    return f"{base} {detail}".strip()


def _request(url: str, token: str, method: str = "GET",
             data: bytes | None = None, content_type: str = "",
             timeout: float = 30.0) -> dict:
    headers = {
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
        "Authorization": f"Bearer {token}",
    }
    if content_type:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(url, data=data, method=method,
                                     headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise SkinError(_http_message(error)) from error
    except urllib.error.URLError as error:
        raise SkinError(
            f"Sin conexión con Minecraft Services: {error.reason}"
        ) from error
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        return {}


def current_skin(token: str) -> dict | None:
    """Skin activa en el perfil de Minecraft (url + variante)."""
    profile = _request(PROFILE_URL, token)
    items = profile.get("skins") or []
    return items[0] if items else None


def download(url: str, timeout: float = 30.0) -> bytes:
    request = urllib.request.Request(
        url, method="GET", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise SkinError(
            f"No se pudo descargar la skin (HTTP {error.code})."
        ) from error
    except urllib.error.URLError as error:
        raise SkinError(f"Sin conexión: {error.reason}") from error


def upload_skin(token: str, data: bytes, model: str = MODEL_CLASSIC) -> dict:
    """Sube la skin a la cuenta (POST /minecraft/profile/skins)."""
    validate(data)
    variant = MODEL_SLIM if model == MODEL_SLIM else MODEL_CLASSIC
    boundary = "----AZeroCraft" + _uuid.uuid4().hex
    parts: list[bytes] = [
        (f"--{boundary}\r\nContent-Disposition: form-data; "
         f'name="variant"\r\n\r\n{variant}\r\n').encode("utf-8"),
        (f"--{boundary}\r\nContent-Disposition: form-data; "
         f'name="file"; filename="skin.png"\r\n'
         "Content-Type: image/png\r\n\r\n").encode("utf-8"),
        data,
        b"\r\n",
        f"--{boundary}--\r\n".encode("utf-8"),
    ]
    return _request(
        SKIN_URL, token, method="POST", data=b"".join(parts),
        content_type=f"multipart/form-data; boundary={boundary}")


def reset_skin(token: str) -> None:
    """Devuelve la cuenta a la skin por defecto de Minecraft."""
    _request(SKIN_URL, token, method="DELETE")


# --------------------------------------------------------- uso sin conexion
# Minecraft pinta la skin por defecto (Steve/Alex) a los jugadores sin
# conexion o sin sesion. Un resource pack local que sustituya esas texturas
# hace que la skin del launcher se vea en partidas offline, sin mods, sin
# cuenta y sin internet.
PACK_FILE_NAME = "AZeroCraft-Skin.zip"
PACK_ENTRY = f"file/{PACK_FILE_NAME}"

# Todas las rutas conocidas de la textura por defecto: las modernas
# (1.20.2+) y las clasicas, en sus variantes ancha y slim. Las versiones
# ignoran las que no usan.
PACK_TEXTURES = (
    "assets/minecraft/textures/entity/player/wide/steve.png",
    "assets/minecraft/textures/entity/player/wide/alex.png",
    "assets/minecraft/textures/entity/player/slim/steve.png",
    "assets/minecraft/textures/entity/player/slim/alex.png",
    "assets/minecraft/textures/entity/steve.png",
    "assets/minecraft/textures/entity/alex.png",
)

_PACK_FORMAT = 15  # 1.20.1; el rango de abajo cubre el resto de versiones


def resourcepacks_dir() -> Path:
    folder = paths.MC_DIR / "resourcepacks"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise SkinError(
            f"No se pudo crear {folder}: {error}") from error
    return folder


def resource_pack_path() -> Path:
    return resourcepacks_dir() / PACK_FILE_NAME


def write_resource_pack(data: bytes) -> Path:
    """Genera el resource pack con la skin (texturas por defecto)."""
    validate(data)
    target = resource_pack_path()
    meta = {
        "pack": {
            "pack_format": _PACK_FORMAT,
            "supported_formats": {"min_inclusive": 1, "max_inclusive": 99},
            "description": "AZeroCraft · skin local",
        }
    }
    try:
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("pack.mcmeta",
                             json.dumps(meta, ensure_ascii=False, indent=2))
            for name in PACK_TEXTURES:
                archive.writestr(name, data)
    except OSError as error:
        raise SkinError(
            f"No se pudo escribir el resource pack: {error}") from error
    return target


def _options_path() -> Path:
    return paths.MC_DIR / "options.txt"


def _read_options() -> list[str]:
    path = _options_path()
    if not path.is_file():
        return []
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as error:
        raise SkinError(f"No se pudo leer options.txt: {error}") from error


def _write_options(lines: list[str]) -> None:
    path = _options_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file():
            backup = path.with_name(path.name + ".azero-bak")
            if not backup.exists():
                shutil.copy2(path, backup)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8",
                        newline="\n")
    except OSError as error:
        raise SkinError(f"No se pudo escribir options.txt: {error}") from error


def _list_value(line: str) -> list[str]:
    raw = line.split(":", 1)[1].strip() if ":" in line else ""
    try:
        values = json.loads(raw)
    except ValueError:
        return []
    return [str(item) for item in values] if isinstance(values, list) else []


def _set_entry(lines: list[str], key: str, entry: str,
               present: bool) -> list[str]:
    prefix = f"{key}:"
    for index, line in enumerate(lines):
        if not line.startswith(prefix):
            continue
        values = [item for item in _list_value(line) if item != entry]
        if present:
            values.append(entry)
        lines[index] = prefix + json.dumps(values, ensure_ascii=False)
        return lines
    if present:
        lines.append(prefix + json.dumps([entry], ensure_ascii=False))
    return lines


def is_resource_pack_enabled() -> bool:
    """True si el pack del launcher esta en options.txt."""
    for line in _read_options():
        if line.startswith("resourcePacks:"):
            return PACK_ENTRY in _list_value(line)
    return False


def resource_pack_exists() -> bool:
    return (paths.MC_DIR / "resourcepacks" / PACK_FILE_NAME).is_file()


def enable_resource_pack() -> bool:
    """Activa el pack en options.txt (solo toca resourcePacks/incompatibles).

    Modifica unicamente esas dos claves: el resto de opciones del juego se
    conserva tal cual y, antes de escribir, se guarda options.txt.azero-bak
    la primera vez.
    """
    lines = _read_options()
    lines = _set_entry(lines, "resourcePacks", PACK_ENTRY, True)
    # Evita el aviso de "pack incompatible" en versiones con otro formato.
    lines = _set_entry(lines, "incompatibleResourcePacks", PACK_ENTRY, True)
    _write_options(lines)
    return True


def disable_resource_pack() -> bool:
    """Deja de usar el pack en el juego (no borra el archivo)."""
    if not _options_path().is_file():
        return False
    lines = _read_options()
    lines = _set_entry(lines, "resourcePacks", PACK_ENTRY, False)
    lines = _set_entry(lines, "incompatibleResourcePacks", PACK_ENTRY, False)
    _write_options(lines)
    return True
