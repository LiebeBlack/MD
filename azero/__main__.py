"""Permite ejecutar el launcher con `python -m azero`."""

import sys


def _check_python() -> None:
    """PyQt6 requiere CPython compilado con GIL (no free-threaded)."""
    gil_enabled = getattr(sys, "_is_gil_enabled", None)
    if gil_enabled is not None:
        try:
            freethreaded = not gil_enabled()
        except TypeError:
            freethreaded = False
        if freethreaded:
            print(
                "Error: Python free-threaded (3.13t+) no es compatible "
                "con PyQt6. Usa `python -m azero` con un Python normal "
                "o el ejecutable compilado.",
                file=sys.stderr,
            )
            raise SystemExit(2)


def _check_pyqt() -> None:
    """Aviso claro si este Python no tiene PyQt6 (p. ej. el del sistema)."""
    try:
        import PyQt6  # noqa: F401
    except ModuleNotFoundError:
        print(
            "Error: este Python no tiene PyQt6 instalado.\n"
            "Usa el entorno del proyecto o el ejecutable ya compilado:\n"
            "  .\\.venv-build\\Scripts\\python.exe -m azero\n"
            "  dist\\AZeroCraft\\AZeroCraft.exe\n"
            "Si falta el entorno:  .\\build.ps1",
            file=sys.stderr,
        )
        raise SystemExit(2)


if __name__ == "__main__":
    _check_python()
    # Registra las DLL del paquete (VC++ y Qt) antes de importar PyQt6.
    from .runtime_env import configure as _configure_runtime
    _configure_runtime()
    _check_pyqt()
    from .app import main
    raise SystemExit(main())
