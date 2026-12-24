"""Biblioteca portátil: una PC potente analiza y otra recibe el resultado en un archivo .djauto.

Es un ZIP sin nada ejecutable: fichas en JSON, huellas en NPZ y capas en FLAC, con el SHA-256 de cada pieza.
El motor mezcla solo con las capas: no necesita el archivo original. Por eso mismo, un archivo con capas contiene
la música (las cuatro sumadas son la canción): es para las otras PC del dueño. `capas="no"` lleva solo el análisis.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import pickle
import re
import shutil
import tempfile
import time
import zipfile
from pathlib import Path, PureWindowsPath

import numpy as np

from dj_auto import audio as au
from dj_auto.analisis import capas as modulo_capas
from dj_auto.analisis import correccion
from dj_auto.ajustes import proteger
from dj_auto.config import carpeta
from dj_auto.ficha import Biblioteca, genero, plano

FORMATO = 1
MANIFIESTO = "manifiesto.json"
# Lista cerrada: cualquier otro nombre se rechaza, y con eso ninguna ruta puede salir de la biblioteca
NOMBRE = re.compile(r"canciones/([0-9a-f]{16})/(ficha\.json|estructura\.json|palabras\.json|huella-[0-9a-f]{10}\.npz|capas/(?:%s)\.flac)"
                    % "|".join(modulo_capas.CAPAS))
PEQUENO = 32 * 2**20    # tope de fichas y huellas, que se leen enteras en memoria
GRANDE = 4 * 2**30      # tope de una capa
TROZO = 2**20
NUMEROS = ("duracion", "bpm", "confianza_beat", "confianza_uno", "segundos_analisis")


class ErrorBiblioteca(Exception):
    """El archivo no se puede usar; el mensaje explica por qué."""


# ---- Huella sin pickle: un pickle ajeno puede ejecutar código al abrirse

def _a_npz(huella: dict) -> bytes:
    arreglos: dict[str, np.ndarray] = {}

    def quitar(x):
        if isinstance(x, (np.ndarray, np.generic)):
            nombre = f"a{len(arreglos)}"
            arreglos[nombre] = np.asarray(x)
            return {"__arreglo__": nombre}
        if isinstance(x, dict):
            return {k: quitar(v) for k, v in x.items()}
        return [quitar(v) for v in x] if isinstance(x, (list, tuple)) else x

    texto = json.dumps(quitar(huella))
    salida = io.BytesIO()
    np.savez(salida, estructura=np.array(texto), **arreglos)
    return salida.getvalue()


def _de_npz(datos: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(datos)) as z:
        if sum(i.file_size for i in z.infolist()) > 4 * PEQUENO:
            raise ValueError("huella demasiado grande")
    with np.load(io.BytesIO(datos), allow_pickle=False) as z:
        arreglos = {k: z[k] for k in z.files}

    def poner(x):
        if isinstance(x, dict):
            # [()] devuelve el número suelto si no era un arreglo
            return arreglos[x["__arreglo__"]][()] if "__arreglo__" in x else {k: poner(v) for k, v in x.items()}
        return [poner(v) for v in x] if isinstance(x, list) else x

    return poner(json.loads(str(arreglos["estructura"][()])))


# ---- Exportar

def _huellas(base: Path) -> list[tuple[str, bytes]]:
    """Las huellas que esta versión del programa todavía usa; las viejas se rehacen solas."""
    from dj_auto.huella.calcular import VERSION

    salida = []
    for p in sorted(base.glob("huella-*.pkl")):
        h = pickle.loads(p.read_bytes())  # archivo propio, escrito en esta PC
        if h.get("version") == VERSION and re.fullmatch(r"huella-[0-9a-f]{10}", p.stem):
            salida.append((f"{p.stem}.npz", _a_npz(h)))
    return salida


def _en_16_bits(origen: Path, destino: Path) -> Path:
    """Mismo FLAC con 16 bits: pesa menos de la mitad, el programa lo lee igual y la suma cambia unos -89 dB."""
    import soundfile as sf

    x, fs = sf.read(origen, dtype="float32")
    sf.write(destino, np.clip(x, -1, 1), fs, subtype="PCM_16", format="FLAC")
    return destino


def exportar(cfg: dict, destino: str | Path, genero_pedido: str | None = None, capas: str = "24",
             ids: set[str] | None = None, avisar=print) -> dict:
    """Escribe un .djauto. `capas`: "24" copia exacta, "16" más liviana, "no" sin capas. Nada queda a medias."""
    if capas not in ("24", "16", "no"):
        raise ErrorBiblioteca(f"Opción de capas desconocida: {capas}")
    destino = Path(destino)
    try:
        proteger(cfg, destino)
    except ValueError as e:
        raise ErrorBiblioteca(str(e)) from None
    if destino.suffix.lower() != ".djauto":
        destino = destino.with_name(destino.name + ".djauto")
    fichas = Biblioteca(carpeta(cfg, "biblioteca")).todas()
    if genero_pedido:
        hay = sorted({genero(f) for f in fichas if genero(f)})
        fichas = [f for f in fichas if plano(genero(f)) == plano(genero_pedido)]
        if not fichas:
            raise ErrorBiblioteca(f"No hay canciones de '{genero_pedido}'. Géneros: {', '.join(hay) or 'ninguno'}")
    if ids is not None:
        fichas = [f for f in fichas if f["id"] in ids]
    if not fichas:
        raise ErrorBiblioteca("No hay canciones analizadas para exportar")

    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + ".tmp")
    indice: dict[str, dict] = {}
    con_capas = 0

    def meter(z, nombre: str, origen: bytes | Path) -> None:
        # El FLAC ya está comprimido: volver a comprimirlo solo gasta tiempo
        info = zipfile.ZipInfo(nombre)
        info.compress_type = zipfile.ZIP_STORED if nombre.endswith(".flac") else zipfile.ZIP_DEFLATED
        suma, n = hashlib.sha256(), 0
        with (io.BytesIO(origen) if isinstance(origen, bytes) else open(origen, "rb")) as f, \
                z.open(info, "w", force_zip64=True) as s:
            while parte := f.read(TROZO):
                suma.update(parte)
                s.write(parte)
                n += len(parte)
        if nombre != MANIFIESTO:
            indice[nombre] = {"bytes": n, "sha256": suma.hexdigest()}

    try:
        with tempfile.TemporaryDirectory(dir=destino.parent, prefix=".exportar-") as d, zipfile.ZipFile(temporal, "w") as z:
            for n, f in enumerate(fichas, 1):
                base, raiz = carpeta(cfg, "biblioteca") / f["id"], f"canciones/{f['id']}"
                original = carpeta(cfg, "musica") / f["ruta"]
                # De una canción de fuera de `musica/` solo sale el nombre: la ruta completa es privada
                w = PureWindowsPath(f["ruta"])
                datos = f | {"ruta": w.name if w.anchor else f["ruta"], "genero": genero(f) or None,
                             "bytes_original": original.stat().st_size if original.is_file() else None}
                meter(z, f"{raiz}/ficha.json", json.dumps(datos, ensure_ascii=False).encode())
                if (base / "estructura.json").exists():
                    meter(z, f"{raiz}/estructura.json", (base / "estructura.json").read_bytes())
                if (base / "palabras.json").exists():
                    meter(z, f"{raiz}/palabras.json", (base / "palabras.json").read_bytes())
                for nombre, npz in _huellas(base):
                    meter(z, f"{raiz}/{nombre}", npz)
                if capas != "no" and modulo_capas.existen(base / "capas"):
                    con_capas += 1
                    for c in modulo_capas.CAPAS:
                        p = base / "capas" / f"{c}.flac"
                        meter(z, f"{raiz}/capas/{c}.flac", _en_16_bits(p, Path(d) / "capa.flac") if capas == "16" else p)
                avisar(f"{n}/{len(fichas)} {Path(f['ruta']).stem}")
            meter(z, MANIFIESTO, json.dumps({
                "formato": FORMATO, "programa": "DJ AUTO", "creado": time.strftime("%Y-%m-%dT%H:%M:%S"), "capas": capas,
                "canciones": len(fichas), "archivos": indice,
            }).encode())
        with open(temporal, "r+b") as f:
            os.fsync(f.fileno())
        os.replace(temporal, destino)
    except BaseException:
        temporal.unlink(missing_ok=True)
        raise
    r = {"archivo": destino, "canciones": len(fichas), "con_capas": con_capas, "bytes": destino.stat().st_size}
    avisar(f"{len(fichas)} canciones en {destino} ({r['bytes'] / 2**20:.0f} MB), {con_capas} con capas")
    if con_capas:
        avisar("Este archivo contiene la música separada en capas: úsalo solo entre tus PC, no lo publiques.")
    return r


# ---- Importar

def _leer_pequeno(z: zipfile.ZipFile, nombre: str, tope: int = PEQUENO) -> bytes:
    if z.getinfo(nombre).file_size > tope:
        raise ErrorBiblioteca(f"{nombre} es demasiado grande para ser válido")
    return z.read(nombre)


def _revisar(z: zipfile.ZipFile) -> dict[str, dict]:
    """Comprueba nombres, tamaños y lista de piezas antes de escribir nada."""
    piezas = {}
    for i in z.infolist():
        # orig_filename conserva lo que ZipFile normaliza: barras invertidas y caracteres nulos
        if i.filename in piezas or i.orig_filename != i.filename or i.flag_bits & 1 \
                or not (i.filename == MANIFIESTO or NOMBRE.fullmatch(i.filename)):
            raise ErrorBiblioteca(f"El archivo trae una ruta que no corresponde ({i.orig_filename[:80]!r}). No se importó nada")
        piezas[i.filename] = i
    if MANIFIESTO not in piezas:
        raise ErrorBiblioteca("No es una biblioteca de DJ AUTO: falta el manifiesto")
    try:
        m = json.loads(_leer_pequeno(z, MANIFIESTO, 4 * PEQUENO))
        formato, indice = int(m["formato"]), {str(k): (int(v["bytes"]), str(v["sha256"])) for k, v in m["archivos"].items()}
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ErrorBiblioteca("El manifiesto está dañado. No se importó nada") from e
    if formato != FORMATO:
        raise ErrorBiblioteca(f"Se hizo con otra versión del programa (formato {formato}; este lee el {FORMATO})")
    del piezas[MANIFIESTO]
    if set(indice) != set(piezas) or any(piezas[k].file_size != n or n > GRANDE for k, (n, _) in indice.items()):
        raise ErrorBiblioteca("El archivo está incompleto o fue modificado: sus piezas no coinciden con la lista. No se importó nada")
    canciones: dict[str, dict] = {}
    for nombre, (n, suma) in indice.items():
        id, pieza = NOMBRE.fullmatch(nombre).groups()
        canciones.setdefault(id, {})[pieza] = (nombre, n, suma)
    if any("ficha.json" not in c for c in canciones.values()):
        raise ErrorBiblioteca("Falta la ficha de una canción. No se importó nada")
    return canciones


def _sacar(z: zipfile.ZipFile, pieza: tuple[str, int, str], destino: Path | None = None) -> bytes:
    """Copia una pieza comprobando su SHA-256. Sin destino la devuelve en memoria."""
    nombre, total, esperado = pieza
    if destino is None and total > PEQUENO:
        raise ErrorBiblioteca("trae una pieza demasiado grande")
    suma, memoria, n = hashlib.sha256(), io.BytesIO(), 0
    with z.open(nombre) as f, (open(destino, "wb") if destino else memoria) as s:
        while parte := f.read(TROZO):
            n += len(parte)
            suma.update(parte)
            s.write(parte)
        datos = b"" if destino else memoria.getvalue()
    if n != total or suma.hexdigest() != esperado:
        raise ErrorBiblioteca(f"{nombre.split('/', 2)[2]} está dañado")
    return datos


def _validar_ficha(datos: bytes, id: str, compas: int) -> dict:
    """Una ficha ajena no se cree: tipos, números, ruta relativa y correcciones que se puedan aplicar."""
    f = json.loads(datos)
    r = {k: float(f[k]) for k in NUMEROS} | {k: str(f[k]) for k in ("ruta", "modelo")}
    r |= {"id": id, "tiempos": [float(x) for x in f["tiempos"]], "unos": [int(bool(x)) for x in f["unos"]],
          "mapa_tempo": [float(x) for x in f["mapa_tempo"]], "correcciones": list(f["correcciones"]), "veredicto": f["veredicto"],
          "genero": str(f["genero"])[:100] if f.get("genero") else None}
    w = PureWindowsPath(r["ruta"])
    if not r["ruta"] or w.anchor or ".." in w.parts or re.search(r'[<>:"|?*\x00-\x1f]', r["ruta"]):
        raise ValueError("su ruta no es válida")
    if f["id"] != id or r["veredicto"] not in (None, "bien", "mal") or not 0 < r["duracion"] < 86400 \
            or len(r["tiempos"]) != len(r["unos"]) or not all(map(math.isfinite, r["tiempos"] + r["mapa_tempo"] + [r[k] for k in NUMEROS])):
        raise ValueError("su ficha tiene datos inválidos")
    correccion.aplicar(r["tiempos"], r["unos"], r["correcciones"], compas, r["duracion"])
    tamano = f.get("bytes_original")
    return r | {"bytes_original": tamano if isinstance(tamano, int) else None}


class _Musica:
    """Encuentra los archivos del usuario por contenido. Solo lee completos los que pesan lo mismo que alguno buscado."""

    def __init__(self, cfg: dict):
        from dj_auto import ajustes
        from dj_auto.proceso import reunir

        self.por_id, self.por_tamano = {}, {}
        for archivo, ruta, _ in reunir(cfg, ajustes.leer()["fuentes"]):
            self.por_tamano.setdefault(archivo.stat().st_size, []).append((archivo, ruta))

    def buscar(self, id: str, tamano: int | None) -> str | None:
        """La ruta que se guarda en la ficha, o None si el usuario no tiene ese archivo."""
        for t in [tamano] if tamano else list(self.por_tamano):
            for archivo, ruta in self.por_tamano.pop(t, []):
                try:
                    self.por_id.setdefault(au.huella_archivo(archivo), ruta)
                except OSError:
                    continue  # un archivo abierto por otro programa no detiene la importación
        return self.por_id.get(id)


def _revisar_capas(sitio: Path, duracion: float) -> None:
    import soundfile as sf

    datos = [sf.info(sitio / f"{c}.flac") for c in modulo_capas.CAPAS]
    if any(d.samplerate != modulo_capas.FS or d.channels != 2 or d.frames != datos[0].frames for d in datos) \
            or abs(datos[0].frames / modulo_capas.FS - duracion) > 1:
        raise ErrorBiblioteca("sus capas no corresponden a la canción")


def _versiones(cfg: dict) -> set[str]:
    from dj_auto.proceso import version_analisis

    return {version_analisis(cfg, p["modelo_beats"]) for p in cfg["perfiles"].values()}


def importar(cfg: dict, archivo: str | Path, avisar=print) -> dict:
    """Añade las canciones de un .djauto. Cada una entra completa o no entra. Lo hecho a mano en esta PC no se toca."""
    from dj_auto.huella.calcular import VERSION

    archivo, destino = Path(archivo), carpeta(cfg, "biblioteca")
    if not archivo.is_file():
        raise ErrorBiblioteca(f"No existe {archivo}")
    try:
        z = zipfile.ZipFile(archivo)
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError) as e:
        raise ErrorBiblioteca("El archivo está dañado o incompleto: vuelve a copiarlo. No se importó nada") from e
    r = {"nuevas": 0, "completadas": 0, "iguales": 0, "con_musica": 0, "sin_musica": [], "errores": []}
    with z:
        canciones = _revisar(z)
        biblioteca, musica, actuales = Biblioteca(destino), _Musica(cfg), _versiones(cfg)
        falta = sum(n for id, c in canciones.items() if not modulo_capas.existen(destino / id / "capas") for _, n, _ in c.values())
        libre = shutil.disk_usage(destino).free
        if falta + 2**30 > libre:
            raise ErrorBiblioteca(f"No alcanza el disco: hacen falta {falta / 2**30 + 1:.1f} GB y hay {libre / 2**30:.1f} GB")
        for id, piezas in canciones.items():
            nombre = id
            try:
                f = _validar_ficha(_sacar(z, piezas["ficha.json"]), id, cfg["beats"]["tiempos_por_compas"])
                nombre = Path(f["ruta"]).stem
                previa, base = biblioteca.leer(id), destino / id
                ruta = previa["ruta"] if previa and (carpeta(cfg, "musica") / previa["ruta"]).is_file() else musica.buscar(id, f["bytes_original"])
                trae_capas = all(f"capas/{c}.flac" in piezas for c in modulo_capas.CAPAS)
                faltan_capas = not modulo_capas.existen(base / "capas")
                if faltan_capas and not trae_capas and not ruta:
                    raise ErrorBiblioteca("no trae capas y tampoco tienes su archivo de música")
                cambios = 0
                with tempfile.TemporaryDirectory(dir=destino, prefix=".importar-") as d:
                    d, listos = Path(d), []
                    if faltan_capas and trae_capas:
                        for c in modulo_capas.CAPAS:
                            _sacar(z, piezas[f"capas/{c}.flac"], d / f"{c}.flac")
                            listos.append((d / f"{c}.flac", base / "capas" / f"{c}.flac"))
                        _revisar_capas(d, f["duracion"])
                    if "estructura.json" in piezas and not (base / "estructura.json").exists():
                        datos = _sacar(z, piezas["estructura.json"])
                        for s in json.loads(datos):
                            if not (isinstance(s["label"], str) and math.isfinite(s["start"]) and math.isfinite(s["end"])):
                                raise ValueError("sus secciones tienen datos inválidos")
                        (d / "estructura.json").write_bytes(datos)
                        listos.append((d / "estructura.json", base / "estructura.json"))
                    if "palabras.json" in piezas and not (base / "palabras.json").exists():
                        datos = _sacar(z, piezas["palabras.json"])
                        for w in json.loads(datos):
                            if not (isinstance(w["palabra"], str) and all(math.isfinite(w[c]) for c in ("inicio", "fin", "prob"))):
                                raise ValueError("sus palabras tienen datos inválidos")
                        (d / "palabras.json").write_bytes(datos)
                        listos.append((d / "palabras.json", base / "palabras.json"))
                    for pieza in piezas:
                        final = base / (Path(pieza).stem + ".pkl")
                        if pieza.endswith(".npz") and not final.exists():
                            h = _de_npz(_sacar(z, piezas[pieza]))
                            if h.get("version") == VERSION:  # las de otra versión se rehacen solas desde las capas
                                (d / final.name).write_bytes(pickle.dumps(h))
                                listos.append((d / final.name, final))
                    for temporal, final in listos:
                        final.parent.mkdir(parents=True, exist_ok=True)
                        os.replace(temporal, final)
                        cambios += 1
                # La ficha va al final: si está, la canción está completa
                a_mano = previa and (previa["correcciones"] or previa["veredicto"])
                mejor = previa and (f["correcciones"] or f["veredicto"] or f["modelo"] in actuales) and any(
                    previa[k] != f[k] for k in ("modelo", "tiempos", "unos", "correcciones", "veredicto"))
                if not previa or (mejor and not a_mano):
                    # El género viaja con la canción: en la otra PC la música puede estar en una sola carpeta
                    biblioteca.poner(f | {"ruta": ruta or (previa or f)["ruta"], "genero": (previa or {}).get("genero") or f["genero"]})
                    cambios += 1
                elif ruta and ruta != previa["ruta"]:
                    biblioteca.actualizar_ruta(id, ruta)
                r["nuevas" if not previa else "completadas" if cambios else "iguales"] += 1
                if ruta:
                    r["con_musica"] += 1
                else:
                    r["sin_musica"].append(nombre)
                avisar(f"{'nueva     ' if not previa else 'completada' if cambios else 'ya estaba '} {nombre}"
                       + (" (se respetan tus correcciones)" if a_mano else ""))
            except (ErrorBiblioteca, ValueError, KeyError, TypeError, LookupError, zipfile.BadZipFile, EOFError, RuntimeError) as e:
                # RuntimeError incluye los fallos de soundfile al abrir una capa
                r["errores"].append((nombre, str(e) or type(e).__name__))
                avisar(f"ERROR      {nombre}: {r['errores'][-1][1]}")
    avisar(f"{r['nuevas']} nuevas, {r['completadas']} completadas, {r['iguales']} ya estaban, {len(r['errores'])} con error")
    if r["sin_musica"]:
        avisar(f"{len(r['sin_musica'])} sin tu archivo original: se mezclan igual con sus capas, pero no se pueden volver a analizar ni revisar")
    return r
