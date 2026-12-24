"""Arranque del programa instalado: separa programa y datos, prepara el entorno y abre la ventana o la consola.

Uso: python -m dj_auto.instalado ventana | consola <orden...> | modelos <orden>
En desarrollo no hace falta: se usa `dj-auto` directamente.
"""

from __future__ import annotations

import os
import runpy
import shutil
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def carpeta_elegida() -> Path:
    """Manda DJ_AUTO_DATOS; si no, la carpeta elegida al instalar; si no, la de datos locales del usuario."""
    if os.environ.get("DJ_AUTO_DATOS"):
        return Path(os.environ["DJ_AUTO_DATOS"])
    elegida = RAIZ / "datos.txt"
    texto = elegida.read_text("utf-8-sig").strip() if elegida.exists() else ""
    return Path(texto) if texto else Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "DJ Auto"


def sembrar_modelos(origen: Path, destino: Path) -> None:
    """Los modelos incluidos aparecen en la carpeta de datos, junto a los descargados. Con enlace no ocupan el doble."""
    for p in origen.rglob("*") if origen.exists() else []:
        final = destino / p.relative_to(origen)
        if p.is_file() and not (final.exists() and final.stat().st_size == p.stat().st_size):
            final.parent.mkdir(parents=True, exist_ok=True)
            temporal = final.with_name(f"{final.name}.{os.getpid()}.tmp")
            try:
                os.link(p, temporal)
            except OSError:   # otro disco, o un sistema de archivos sin enlaces
                shutil.copyfile(p, temporal)
            os.replace(temporal, final)


def preparar() -> Path:
    datos = carpeta_elegida().resolve()
    datos.mkdir(parents=True, exist_ok=True)
    os.environ["DJ_AUTO_DATOS"] = str(datos)
    os.environ["PATH"] = str(RAIZ / "ffmpeg") + os.pathsep + os.environ.get("PATH", "")
    # Lo que las librerías guardan va con los datos: la carpeta del programa no se escribe
    os.environ["NUMBA_CACHE_DIR"] = str(datos / "cache" / "numba")
    os.environ["TORCH_HOME"] = str(datos / "cache" / "torch")
    # La ventana abre otros procesos de Python: heredan esto, sin nada de otros Python que haya en la PC
    os.environ |= {"PYTHONNOUSERSITE": "1", "PYTHONSAFEPATH": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    for sobra in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP"):
        os.environ.pop(sobra, None)
    if (datos / "cuda" / "listo").exists():   # PyTorch para NVIDIA, si el usuario lo añadió
        sys.path.insert(0, str(datos / "cuda"))
        os.environ["PYTHONPATH"] = str(datos / "cuda")
    sembrar_modelos(RAIZ / "modelos", datos / "modelos")
    return datos


def _registro(datos: Path) -> None:
    """Sin consola no hay dónde escribir: los mensajes van a un archivo que no crece sin fin."""
    archivo = datos / "registros" / "ventana.log"
    archivo.parent.mkdir(parents=True, exist_ok=True)
    if archivo.exists() and archivo.stat().st_size > 2**20:
        try:
            archivo.replace(archivo.with_suffix(".anterior.log"))
        except OSError:
            pass   # otra ventana lo tiene abierto
    sys.stdout = sys.stderr = open(archivo, "a", encoding="utf-8", errors="replace", buffering=1)
    print(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}")


def _mostrar_error(texto: str) -> None:
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, texto, "DJ Auto", 0x10)


def main() -> None:
    modo, resto = (sys.argv[1:2] or ["ventana"])[0], sys.argv[2:]
    sin_consola = sys.stdout is None
    try:
        datos = preparar()
        if sin_consola:
            _registro(datos)
        modulo = {"ventana": "dj_auto.app", "consola": "dj_auto.cli", "modelos": "dj_auto.modelos"}[modo]
        sys.argv = ["dj-auto", *resto]
        runpy.run_module(modulo, run_name="__main__")
    except (Exception, SystemExit) as e:
        if isinstance(e, SystemExit) and not isinstance(e.code, str):
            raise
        if not sin_consola:
            raise
        if sys.stderr:
            import traceback

            traceback.print_exc()
        _mostrar_error(f"No se pudo abrir el programa.\n\n{e}\n\nEl detalle está en la carpeta de datos, en registros\\ventana.log")
        sys.exit(1)


if __name__ == "__main__":
    main()
