"""Modelos que no vienen con el programa: se bajan una sola vez de su fuente oficial y se comprueban con SHA-256.

Uso: python -m dj_auto.modelos [estado | demucs | songformer | cuda]
`modelos.json` fija dirección, tamaño y hash de cada archivo: si la fuente cambia algo, no se usa.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from dj_auto.config import RAIZ, carpeta, carpeta_datos

LISTA = json.loads(Path(__file__).with_name("modelos.json").read_text("utf-8"))
DEMUCS = "hub/models--adefossez--HTDemucs"
AVISOS = {
    "demucs": "Separador de instrumentos Demucs (80 MB, huggingface.co/adefossez/HTDemucs). El código es MIT, pero sus autores no "
              "publican una licencia clara para los pesos: úsalo de forma personal.",
    "songformer": "Detector de coros SongFormer (2,6 GB más su entorno, huggingface.co/ASLP-lab/SongFormer). Incluye MuQ, con licencia "
                  "CC BY-NC 4.0: no permite uso comercial. Es opcional: sin él, los coros se estiman.",
    "cuda": "PyTorch con CUDA 13.0 para tarjetas NVIDIA (1,8 GB de descarga, 3 GB en disco, download.pytorch.org). Sirve desde la "
            "serie GTX 16 y RTX 20, con un controlador reciente. Es opcional: sin él, todo corre en el procesador.",
}
PESO_GB = {"beats": 0.2, "demucs": 0.2, "songformer": 7, "cuda": 7}   # espacio libre que hace falta mientras se instala


class ErrorDescarga(RuntimeError):
    """No se pudo bajar o no es el archivo esperado. Es RuntimeError para que el análisis la muestre como error de esa canción."""


def _abrir(url: str, desde: int):
    import ssl
    import urllib.request

    try:
        import truststore

        seguro = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # certificados de Windows, que se actualizan solos
    except ImportError:
        seguro = ssl.create_default_context()
    pedido = urllib.request.Request(url, headers={"User-Agent": "dj-auto"} | ({"Range": f"bytes={desde}-"} if desde else {}))
    return urllib.request.urlopen(pedido, timeout=60, context=seguro)


def bajar(url: str, destino: Path, total: int, sha256: str, paso=lambda hecho, total: None) -> None:
    """Descarga con continuación. El archivo solo aparece con su nombre final si el hash coincide."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".parcial")
    for _ in range(4):   # un corte de red sigue donde quedó
        n = parcial.stat().st_size if parcial.exists() else 0
        if n >= total:
            break
        try:
            with _abrir(url, n) as r, open(parcial, "ab" if n and r.status == 206 else "wb") as f:
                n = f.tell()
                while parte := r.read(2**20):
                    f.write(parte)
                    n += len(parte)
                    paso(n, total)
                    if n > total:
                        break
        except OSError as e:
            fallo = e
        else:
            fallo = "llegó incompleto"
    if not parcial.exists() or parcial.stat().st_size < total:
        raise ErrorDescarga(f"No se pudo bajar {destino.name} ({fallo}). Revisa el internet y vuelve a intentar: sigue donde quedó")
    with open(parcial, "rb") as f:
        bueno = hashlib.file_digest(f, "sha256").hexdigest() == sha256
    if not bueno:
        parcial.unlink()
        raise ErrorDescarga(f"{destino.name} no es el archivo esperado: su contenido no coincide con el publicado. No se usará")
    os.replace(parcial, destino)


def _completo(sitio: Path, nombre: str) -> bool:
    return all((sitio / n).is_file() and (sitio / n).stat().st_size == x["bytes"] for n, x in LISTA[nombre].items())


def _bajar_todo(sitio: Path, nombre: str, avisar, paso) -> None:
    libre = shutil.disk_usage(carpeta_datos()).free / 2**30
    if libre < PESO_GB[nombre]:
        raise ErrorDescarga(f"Hacen falta {PESO_GB[nombre]} GB libres y hay {libre:.1f} GB")
    for n, x in LISTA[nombre].items():
        if not (sitio / n).is_file() or (sitio / n).stat().st_size != x["bytes"]:
            if grande := x["bytes"] > 2**20:
                avisar(f"Descargando {n} ({x['bytes'] / 2**20:.0f} MB)...")
            bajar(x["url"], sitio / n, x["bytes"], x["sha256"], *[paso] * grande)


def asegurar_beats(carpeta_modelos: Path, avisar=print, paso=lambda *_: None) -> None:
    """El modelo del ritmo, comprobado antes de usarse. Si ya está, no consulta internet."""
    if not _completo(carpeta_modelos, "beats"):
        carpeta_modelos.mkdir(parents=True, exist_ok=True)
        _bajar_todo(carpeta_modelos, "beats", avisar, paso)


def asegurar_demucs(carpeta_modelos: Path, avisar=print, paso=lambda *_: None) -> None:
    """Deja Demucs listo para usarse sin internet, en el mismo lugar donde su librería lo busca."""
    hf = carpeta_modelos / "hf"
    revision = LISTA["demucs"]["htdemucs.yaml"]["url"].split("/")[-2]
    sitio, marca = hf / DEMUCS / "snapshots" / revision, hf / DEMUCS / "refs" / "main"
    if not _completo(sitio, "demucs"):
        carpeta_modelos.mkdir(parents=True, exist_ok=True)
        avisar(AVISOS["demucs"])
        _bajar_todo(sitio, "demucs", avisar, paso)
        avisar("Demucs listo")
    if not marca.exists() or marca.read_text("ascii").strip() != revision:
        marca.parent.mkdir(parents=True, exist_ok=True)
        marca.write_text(revision, "ascii")


def _python() -> str:
    p = Path(sys.executable)
    return str(p.with_name("python.exe") if p.name.lower() == "pythonw.exe" else p)


def _correr(orden: list[str], avisar) -> None:
    p = subprocess.Popen(orden, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    ultimas = []
    for linea in p.stdout:
        if linea.strip():
            ultimas = [*ultimas[-4:], linea.strip()]
            avisar(linea.rstrip()[:160])
    if p.wait():
        raise ErrorDescarga("Falló la instalación: " + " | ".join(ultimas))


def _pip(python: str, requisitos: Path, avisar, *mas: str) -> None:
    """Cada paquete lleva su hash en la lista: pip rechaza cualquier otro."""
    _correr([python, "-I", "-X", "utf8", "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir", "--progress-bar", "off",
             "--require-hashes", "--only-binary", ":all:", "-r", str(requisitos), *mas], avisar)


def tarjeta() -> str | None:
    """Nombre de la tarjeta NVIDIA, o None."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"], capture_output=True, text=True,
                           timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def carpeta_cuda() -> Path:
    return carpeta_datos() / "cuda"


def instalar_songformer(cfg: dict, avisar=print, paso=lambda *_: None) -> None:
    sitio = carpeta(cfg, "modelos") / "songformer"
    avisar(AVISOS["songformer"])
    con_tarjeta = bool(tarjeta())
    if not con_tarjeta:
        avisar("Sin tarjeta NVIDIA es lento y pide unos 9 GB de RAM: conviene analizar en otra PC y traer la biblioteca con `importar`.")
    entorno, listo = sitio / ".venv", sitio / ".venv" / "listo"
    if not listo.exists():
        _correr([_python(), "-I", "-X", "utf8", "-m", "venv", str(entorno)], avisar)
        _pip(str(entorno / "Scripts" / "python.exe"),
             RAIZ / "herramientas" / "songformer" / f"requisitos-{'cuda' if con_tarjeta else 'cpu'}.txt", avisar,
             "--no-binary", "muq,antlr4-python3-runtime")   # estos dos solo se publican como código de Python
        listo.touch()
    _bajar_todo(sitio / "repo", "songformer", avisar, paso)
    avisar("SongFormer listo: el próximo análisis marcará los coros")


def instalar_cuda(avisar=print) -> None:
    """PyTorch para NVIDIA en la carpeta de datos, sin tocar el programa. Si no funciona, se borra y se sigue en el procesador."""
    nombre = tarjeta()
    if not nombre:
        raise ErrorDescarga("No encuentro una tarjeta NVIDIA con su controlador instalado")
    avisar(f"{nombre}. {AVISOS['cuda']}")
    if shutil.disk_usage(carpeta_datos()).free / 2**30 < PESO_GB["cuda"]:
        raise ErrorDescarga(f"Hacen falta {PESO_GB['cuda']} GB libres")
    final, temporal = carpeta_cuda(), carpeta_datos() / "cuda.parcial"
    anterior = carpeta_datos() / "cuda.anterior"
    for viejo in (temporal, anterior):
        shutil.rmtree(viejo, ignore_errors=True)
    try:
        _pip(_python(), RAIZ / "herramientas" / "instalador" / "requisitos-cuda.txt", avisar, "--no-deps", "--target", str(temporal))
        prueba = "import sys; sys.path.insert(0, sys.argv[1]); import torch; x = torch.ones(8, device='cuda'); print(torch.__version__, float((x @ x).cpu()))"
        _correr([_python(), "-I", "-c", prueba, str(temporal)], avisar)
        (temporal / "listo").touch()
        if final.exists():   # la que funciona se quita recién cuando la nueva ya se probó
            try:
                final.rename(anterior)
            except OSError as e:
                raise ErrorDescarga("La versión anterior está en uso: cierra el programa y vuelve a intentarlo") from e
        temporal.rename(final)
        shutil.rmtree(anterior, ignore_errors=True)
    except BaseException:
        shutil.rmtree(temporal, ignore_errors=True)
        raise
    avisar("Listo: se usará la tarjeta la próxima vez que abras el programa")


def estado(cfg: dict) -> dict:
    m = carpeta(cfg, "modelos")
    revision = LISTA["demucs"]["htdemucs.yaml"]["url"].split("/")[-2]
    return {"beats": _completo(m, "beats"), "demucs": _completo(m / "hf" / DEMUCS / "snapshots" / revision, "demucs"),
            "songformer": _completo(m / "songformer" / "repo", "songformer") and (m / "songformer/.venv/Scripts/python.exe").exists(),
            "cuda": (carpeta_cuda() / "listo").exists(), "tarjeta": tarjeta()}


def main(args: list[str] | None = None) -> None:
    from dj_auto import config

    args, cfg = sys.argv[1:] if args is None else args, config.cargar()
    orden = args[0] if args else "estado"
    ultimo = [-1]

    def paso(hecho: int, total: int) -> None:
        if (p := hecho * 100 // total) // 10 != ultimo[0]:
            ultimo[0] = p // 10
            print(f"  {p} %", flush=True)

    try:
        if orden == "estado":
            for k, v in estado(cfg).items():
                print(f"{k}: {v if isinstance(v, str) else 'listo' if v else 'no'}")
        elif orden == "demucs":
            asegurar_demucs(carpeta(cfg, "modelos"), print, paso)
        elif orden == "songformer":
            instalar_songformer(cfg, print, paso)
        elif orden == "cuda":
            instalar_cuda()
        else:
            sys.exit(__doc__)
    except ErrorDescarga as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
