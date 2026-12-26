"""Arma la carpeta autónoma de DJ Auto y su instalador. Se repite con un solo comando:

    .venv\\Scripts\\python.exe herramientas\\empacar.py [--sin-instalador]

Deja en salidas/instalador/: `programa/` (Python, librerías para CPU, código, FFmpeg y el modelo de beats) y el .exe de Inno Setup.
Todo lo descargado va fijado con SHA-256. Antes de crear el instalador comprueba que no haya música, votos ni rutas personales.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from importlib import metadata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "salidas" / "instalador"
PROGRAMA = SALIDA / "programa"
FFMPEG = {
    # Compilación LGPL enlazada desde ffmpeg.org. Los cierres de mes se conservan dos años.
    # La variante `shared` no sirve: el Control inteligente de aplicaciones de Windows 11 bloquea sus DLL sin firma
    "url": "https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-30-12-45/ffmpeg-n9.1-7-gb19b76de55-win64-lgpl-9.1.zip",
    "sha256": "b6542fbb6d391bab3c52f77210e2403b3804b90241c3099f8497d8f4ca772536",
    "fuente": "https://github.com/FFmpeg/FFmpeg/tree/b19b76de55 (compilado con https://github.com/BtbN/FFmpeg-Builds)",
}
# Ninguna se carga al tocar ni al analizar. lameenc trae LAME (LGPL) pegado dentro y solo sirve para escribir MP3
SOBRAN = ("lameenc", "hf-xet", "sphn")
SIN_PYTHON = ("tcl", "include", "libs", "Scripts", "Lib/test", "Lib/idlelib", "Lib/tkinter", "Lib/turtledemo", "Lib/lib2to3")
SIN_QT = ("*.exe", "*.lib", "*.pyi", "Qt6Designer*", "QtDesigner*", "Qt6Help*", "QtHelp*", "plugins/designer", "plugins/sqldrivers", "metatypes",
          "include", "typesystems", "doc", "glue", "scripts", "support", "lib", "translations/designer_*", "translations/linguist_*",
          "translations/assistant_*")
QML = ("qml", "plugins/qmltooling", "*Quick*", "Qt6Qml*", "QtQml*", "Qt6Labs*", "QtLabs*", "Qt6Lottie*", "pyside6qml*", "*OpenGL*", "opengl32sw.dll")
MUSICA = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".aiff", ".aif", ".djauto", ".pkl", ".sqlite", ".jsonl"}
# Lo ya entrenado es lo único con votos que viaja, y solo con estos datos: ni comentarios, ni canciones, ni fechas
BASE_VOTOS = "src/dj_auto/motor/base_votos.jsonl"
DATOS_BASE = {"sesion", "archivo", "nota", "mezcla"}
DATOS_MEZCLA = {"tecnica", "beats", "factores", "separacion_ms", "salto_db", "voces", "receta", "opaco_s", "vacio_s", "dura_s", "bateria_db", "salto_tempo", "oficio", "ancla", "frase_cortada_a_s", "frase_cortada_b_s", "generos"}


def decir(texto: str) -> None:
    print(texto, flush=True)


def sha256(p: Path) -> str:
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def quitar(base: Path, *patrones: str) -> None:
    for patron in patrones:
        for p in list(base.glob(patron)):
            shutil.rmtree(p) if p.is_dir() else p.unlink()


# ---- Piezas

def poner_python(destino: Path) -> Path:
    """El Python de uv se puede mover de carpeta: basta copiarlo."""
    origen = next(iter(sorted((RAIZ / ".python").glob("cpython-3.12.*-windows-x86_64-none"))), None)
    if not origen:
        sys.exit("Falta el Python del proyecto: define UV_PYTHON_INSTALL_DIR y ejecuta `uv sync`")
    shutil.copytree(origen, destino, ignore=shutil.ignore_patterns("__pycache__", "EXTERNALLY-MANAGED"))
    quitar(destino, *SIN_PYTHON, "DLLs/_tkinter.pyd", "DLLs/tcl*.dll", "DLLs/tk*.dll", "DLLs/_test*.pyd", "DLLs/_ctypes_test.pyd")
    return destino / "python.exe"


def poner_paquetes(python: Path) -> Path:
    uv = shutil.which("uv") or sys.exit("No encuentro uv")
    subprocess.run([uv, "pip", "install", "--python", str(python), "--break-system-packages", "--link-mode", "copy", "--require-hashes",
                    "--only-binary", ":all:", "--no-config", "--index-strategy", "unsafe-best-match",
                    "-r", str(RAIZ / "herramientas/instalador/requisitos-cpu.txt")], check=True, cwd=SALIDA)
    subprocess.run([uv, "pip", "uninstall", "--python", str(python), "--break-system-packages", "--no-config", *SOBRAN], check=True, cwd=SALIDA)
    quitar(python.parent, "Scripts")   # accesos de consola: llevan escrita la ruta de esta PC y no se usan
    return python.parent / "Lib" / "site-packages"


def recortar(sitio: Path) -> None:
    """Quita pruebas, cabeceras y herramientas de desarrollo. La prueba real del paquete confirma que nada hacía falta."""
    for p in sorted(sitio.rglob("tests"), reverse=True):
        if p.is_dir():
            shutil.rmtree(p)
    quitar(sitio, "torch/include", "torch/share", "torch/bin/*.exe", "torch/lib/*.lib", "torch/test", "sklearn/datasets/data", "sklearn/datasets/images",
           "scipy/datasets", "joblib/test", "*/__pycache__", "**/*.pdb",
           # De PortAudio basta la de 64 bits; las ASIO llevan partes de Steinberg con otra licencia
           "_sounddevice_data/portaudio-binaries/*asio*", "_sounddevice_data/portaudio-binaries/*32bit*",
           "_sounddevice_data/portaudio-binaries/*arm64*", "_sounddevice_data/portaudio-binaries/*.dylib")
    qt = sitio / "PySide6"
    quitar(qt, *SIN_QT)
    usa_qml = any(re.search(r"Qt(Quick|Qml|OpenGL)", p.read_text("utf-8")) for p in (RAIZ / "src").rglob("*.py"))
    if not usa_qml:
        quitar(qt, *QML)
    # torch pide las bibliotecas de Visual C++. PySide6 las trae: van junto a python.exe para no depender de la PC
    for dll in ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "vcomp140.dll", "concrt140.dll"):
        shutil.copy2(qt / dll, sitio.parents[1] / dll)


def poner_codigo(programa: Path) -> None:
    sin = shutil.ignore_patterns("__pycache__", "*.pyc", "*.tmp")
    shutil.copytree(RAIZ / "src" / "dj_auto", programa / "src" / "dj_auto", ignore=sin)
    shutil.copy2(RAIZ / "config.yaml", programa / "config.yaml")
    (programa / "herramientas").mkdir()
    shutil.copy2(RAIZ / "herramientas" / "vigilar.py", programa / "herramientas")
    shutil.copytree(RAIZ / "herramientas" / "songformer", programa / "herramientas" / "songformer", ignore=sin)
    (programa / "herramientas" / "instalador").mkdir()
    shutil.copy2(RAIZ / "herramientas/instalador/requisitos-cuda.txt", programa / "herramientas/instalador")
    shutil.copy2(RAIZ / "herramientas/instalador/dj-auto.ico", programa / "dj-auto.ico")
    # La lista de la fase 0 trae votos del usuario: el programa instalado lleva una vacía
    (programa / "evaluacion").mkdir()
    (programa / "evaluacion" / "fase0_votos.json").write_text('{"minimo": 0, "canciones": []}\n', "utf-8")
    (programa / "python/Lib/site-packages/dj-auto.pth").write_text("..\\..\\..\\src\n", "ascii")
    # -I: ignora variables y paquetes de otros Python de la PC. -B: no escribe en la carpeta del programa
    (programa / "dj-auto.cmd").write_text(
        '@echo off\r\nrem Consola: dj-auto analizar, dj-auto dj Cumbia, dj-auto importar archivo.djauto...\r\nsetlocal\r\nset MODO=consola\r\n'
        'if /i "%~1"=="modelos" (set MODO=) \r\n"%~dp0python\\python.exe" -I -B -X utf8 -m dj_auto.instalado %MODO% %*\r\n', "ascii", newline="")


def poner_modelo(programa: Path) -> None:
    """Solo Beat This!: sus pesos son MIT. Demucs y SongFormer los baja el programa de su fuente oficial."""
    (programa / "modelos").mkdir()
    for nombre, x in json.loads((RAIZ / "src/dj_auto/modelos.json").read_text("utf-8"))["beats"].items():
        origen = RAIZ / "modelos" / nombre
        if not origen.exists():
            bajar(x["url"], origen, x["sha256"])
        if sha256(origen) != x["sha256"]:
            sys.exit(f"{nombre} no es el archivo esperado")
        shutil.copy2(origen, programa / "modelos" / nombre)


def bajar(url: str, destino: Path, esperado: str) -> Path:
    if not (destino.exists() and sha256(destino) == esperado):
        import urllib.request

        decir(f"Descargando {url}")
        destino.parent.mkdir(parents=True, exist_ok=True)
        parcial = destino.with_name(destino.name + ".parcial")
        urllib.request.urlretrieve(url, parcial)
        if sha256(parcial) != esperado:
            sys.exit(f"{destino.name} no coincide con su hash")
        parcial.replace(destino)
    return destino


def poner_ffmpeg(programa: Path) -> None:
    paquete = bajar(FFMPEG["url"], SALIDA / "descargas" / FFMPEG["url"].rsplit("/", 1)[1], FFMPEG["sha256"])
    (programa / "ffmpeg").mkdir()
    with zipfile.ZipFile(paquete) as z:
        for i in z.infolist():
            if (nombre := Path(i.filename).name) in ("ffmpeg.exe", "LICENSE.txt"):
                (programa / "ffmpeg" / nombre).write_bytes(z.read(i))
    r = subprocess.run([programa / "ffmpeg" / "ffmpeg.exe", "-version"], capture_output=True, text=True, check=True).stdout
    if "--enable-gpl" in r or "--enable-nonfree" in r:
        sys.exit("Este FFmpeg no es LGPL")
    (programa / "ffmpeg" / "COMPILACION.txt").write_text(r, "utf-8")


# ---- Licencias

def poner_licencias(programa: Path) -> None:
    destino, filas = programa / "licencias", []
    destino.mkdir()
    for d in sorted(metadata.distributions(path=[str(programa / "python/Lib/site-packages")]), key=lambda d: d.metadata["Name"].lower()):
        m, nombre = d.metadata, d.metadata["Name"]
        clases = [c.split(" :: ")[-1] for c in m.get_all("Classifier") or [] if c.startswith("License ::")]
        tipo = m.get("License-Expression") or (m.get("License", "").splitlines() or [""])[0][:80] or ", ".join(clases) or "ver sus textos"
        textos = [f for f in d.files or [] if f.suffix not in (".py", ".pyi", ".pyc") and
                  (re.match(r"licen[cs]e|copying|notice|authors", f.name, re.I) or ".dist-info" in str(f) and "licenses" in f.parts)]
        for f in textos:
            if (origen := Path(d.locate_file(f))).is_file():
                final = destino / nombre / re.sub(r"^.*?\.dist-info[\\/](licenses[\\/])?", "", str(f)).replace("\\", "/").replace("/", "_")
                final.parent.mkdir(exist_ok=True)
                shutil.copy2(origen, final)
        filas.append(f"{nombre} {d.version}: {tipo}" + ("" if textos else " (el paquete no trae el texto)"))
    shutil.copy2(programa / "python" / "LICENSE.txt", destino / "Python.txt")
    shutil.copy2(programa / "ffmpeg" / "LICENSE.txt", destino / "FFmpeg.txt")
    for texto in (RAIZ / "herramientas/instalador/licencias").glob("*.txt"):   # la LGPL 3 y la GPL 3 en que se apoya
        shutil.copy2(texto, destino / texto.name)
    propio = RAIZ / "herramientas" / "instalador" / "TERCEROS.txt"
    (destino / "LEEME.txt").write_text(
        propio.read_text("utf-8").replace("{FFMPEG}", FFMPEG["fuente"]) + "\n\nPaquetes de Python incluidos\n\n" + "\n".join(filas) + "\n", "utf-8")


# ---- Comprobación

def _marcas() -> list[bytes]:
    """Textos que delatarían a esta PC o a su dueño, en minúsculas."""
    casa, marcas = str(Path.home()), set()
    correo = subprocess.run(["git", "config", "user.email"], capture_output=True, text=True, cwd=RAIZ).stdout.strip()
    for texto in filter(None, (casa, str(RAIZ), correo, casa.replace(":", "").replace("\\", "/").join(("/", "")))):
        for t in {texto, texto.replace("\\", "/"), texto.replace("\\", "\\\\")}:
            marcas |= {t.lower().encode("utf-8"), t.lower().encode("utf-16-le")}
    return sorted(marcas)


def _base_limpia(p: Path) -> bool:
    filas = [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]
    return all(set(f) <= DATOS_BASE and set(f["mezcla"]) <= DATOS_MEZCLA and f["sesion"].startswith("base-") for f in filas)


def comprobar(carpeta: Path, marcas: list[bytes] | None = None, privadas: list[Path] | None = None) -> list[str]:
    """Lo que no debería estar en el paquete: música, bibliotecas, votos, correo o rutas personales. Lista vacía si está limpio."""
    marcas = _marcas() if marcas is None else marcas
    privadas = [RAIZ / n for n in ("musica", "mezclas_dj", "biblioteca", "evaluacion", "salidas/mezclas", "salidas/clics")] if privadas is None else privadas
    # Copias exactas de archivos del usuario, aunque tengan otro nombre
    por_tamano: dict[int, list[Path]] = {}
    for base in privadas:
        for p in base.rglob("*") if base.exists() else []:
            if p.is_file() and p.stat().st_size:
                por_tamano.setdefault(p.stat().st_size, []).append(p)
    problemas = []
    for p in sorted(carpeta.rglob("*")):
        if not p.is_file():
            continue
        nombre, total = p.relative_to(carpeta).as_posix(), p.stat().st_size
        if nombre == BASE_VOTOS:
            if not _base_limpia(p):
                problemas.append(f"{nombre}: trae más que votos y medidas")
        elif p.suffix.lower() in MUSICA or p.name.lower() in ("ajustes.json", "escuchas.jsonl", "aprendizaje.jsonl", "votos.jsonl", "mezclas_dj.jsonl", ".env"):
            problemas.append(f"{nombre}: tipo de archivo que no debe ir")
        if p.name == "fase0_votos.json" and json.loads(p.read_text("utf-8"))["canciones"]:
            problemas.append(f"{nombre}: trae votos")
        if total in por_tamano and sha256(p) in {sha256(x) for x in por_tamano[total]}:
            problemas.append(f"{nombre}: es copia de un archivo del usuario")
        with open(p, "rb") as f:
            cola = b""
            while parte := f.read(2**24):
                bajo = cola + parte.lower()
                if malas := [m for m in marcas if m in bajo]:
                    problemas.append(f"{nombre}: contiene {malas[0].replace(bytes(1), b'').decode('utf-8', 'replace')!r}")
                    break
                cola = bajo[-512:]
    return problemas


# ---- Todo junto

def compilar(programa: Path) -> None:
    """Deja el código ya compilado, sin la ruta de esta PC y válido aunque cambien las fechas al instalar."""
    for sub in ("python/Lib", "src", "herramientas"):
        subprocess.run([programa / "python/python.exe", "-I", "-B", "-m", "compileall", "-q", "-f", "-j", "4", "--invalidation-mode", "unchecked-hash",
                        "-s", str(programa), "-x", r"lib2to3|bad_coding|badsyntax", str(programa / sub)], check=False)


def buscar_inno() -> Path | None:
    sitios = [RAIZ / "modelos/innosetup", Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Inno Setup 6",
              Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6"]
    return next((s / "ISCC.exe" for s in sitios if (s / "ISCC.exe").is_file()), None)


def tamano(carpeta: Path) -> int:
    return sum(p.stat().st_size for p in carpeta.rglob("*") if p.is_file())


def version() -> str:
    return re.search(r'^version = "(.+)"', (RAIZ / "pyproject.toml").read_text("utf-8"), re.M)[1]


def main() -> None:
    p = argparse.ArgumentParser(description="Arma el instalador de DJ Auto")
    p.add_argument("--sin-instalador", action="store_true", help="solo la carpeta autónoma")
    p.add_argument("--solo-codigo", action="store_true", help="reutiliza Python y librerías ya armados; cambia solo el código")
    args, t0 = p.parse_args(), time.monotonic()
    SALIDA.mkdir(parents=True, exist_ok=True)
    inno = args.sin_instalador or buscar_inno() or sys.exit("Falta Inno Setup 6: winget install --id JRSoftware.InnoSetup --scope user")
    python = PROGRAMA / "python" / "python.exe"
    if args.solo_codigo and python.exists():
        for x in PROGRAMA.iterdir():
            if x.name not in ("python", "ffmpeg", "modelos"):
                shutil.rmtree(x) if x.is_dir() else x.unlink()
        for x in [*python.parent.rglob("*.nbc"), *python.parent.rglob("*.nbi")]:   # quedan si alguien usó esta carpeta, con rutas de esta PC
            x.unlink()
    else:
        if PROGRAMA.exists():
            shutil.rmtree(PROGRAMA)
        decir("Python y librerías...")
        poner_python(python.parent)
        recortar(poner_paquetes(python))
        poner_ffmpeg(PROGRAMA)
        poner_modelo(PROGRAMA)
    decir("Código y licencias...")
    poner_codigo(PROGRAMA)
    poner_licencias(PROGRAMA)
    compilar(PROGRAMA)
    decir("Comprobando que no haya nada personal...")
    if problemas := comprobar(PROGRAMA):
        sys.exit("El paquete NO está limpio:\n" + "\n".join(problemas[:40]))
    decir(f"Carpeta autónoma: {PROGRAMA} ({tamano(PROGRAMA) / 2**20:.0f} MB), limpia")
    if args.sin_instalador:
        return
    # Comprimir usa mucha memoria y procesador: va con vigilante. Si se corta, no queda un instalador a medias con el nombre bueno
    exe, taller = SALIDA / f"DJ-Auto-{version()}-instalador.exe", SALIDA / "a medias"
    shutil.rmtree(taller, ignore_errors=True)
    exe.unlink(missing_ok=True)
    r = subprocess.run([sys.executable, str(RAIZ / "herramientas/vigilar.py"), str(inno), "/Qp", f"/DVersion={version()}", f"/DPrograma={PROGRAMA}",
                        f"/O{taller}", str(RAIZ / "herramientas/instalador/dj-auto.iss")])
    if r.returncode:
        shutil.rmtree(taller, ignore_errors=True)
        sys.exit("No se pudo crear el instalador. La carpeta autónoma está lista: repite con --solo-codigo")
    datos = (taller / exe.name).read_bytes().lower()
    if any(m in datos for m in _marcas()):
        sys.exit("El instalador contiene rutas o datos de esta PC")
    (taller / exe.name).replace(exe)
    taller.rmdir()
    decir(f"Instalador: {exe} ({exe.stat().st_size / 2**20:.0f} MB) en {(time.monotonic() - t0) / 60:.1f} min\nSHA-256 {sha256(exe)}")


if __name__ == "__main__":
    main()
