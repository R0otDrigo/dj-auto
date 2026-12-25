"""Une lectura, análisis, ficha y clics."""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from dj_auto import audio as au
from dj_auto.analisis import clics, correccion
from dj_auto.config import carpeta, elegir_perfil, limitar_equipo
from dj_auto.ficha import Biblioteca, genero as genero_guardado


def ruta_clics(cfg: dict, ficha: dict) -> Path:
    nombre = re.sub(r'[<>:"/\\|?*]', "_", Path(ficha["ruta"]).stem)[:100]
    return carpeta(cfg, "salidas") / "clics" / f"{nombre} [{ficha['id'][:6]}].wav"


def version_analisis(cfg: dict, modelo: str) -> str:
    """Cambia si cambia el modelo, la configuración de beats o el código que los calcula."""
    codigo = b"".join((Path(__file__).parent / "analisis" / n).read_bytes() for n in ("beats.py", "decodificar.py"))
    marca = hashlib.sha256(codigo + json.dumps(cfg["beats"], sort_keys=True).encode()).hexdigest()[:8]
    return f"{modelo}-{marca}"


def generar_clics(cfg: dict, ficha: dict, sonido=None) -> Path:
    """Escribe el WAV de control con las correcciones aplicadas."""
    fs = cfg["audio"]["frecuencia"]
    if sonido is None:
        sonido = au.leer(carpeta(cfg, "musica") / ficha["ruta"], fs)
    t, u = correccion.aplicar(
        ficha["tiempos"], ficha["unos"], ficha["correcciones"],
        cfg["beats"]["tiempos_por_compas"], ficha["duracion"],
    )
    destino = ruta_clics(cfg, ficha)
    clics.guardar(destino, sonido, t, u, cfg["clics"], fs)
    return destino


class DeCarpeta(str):
    """Género deducido del nombre de una carpeta: sirve para una canción nueva, pero no pisa uno ya guardado."""


def _genero(previa: dict | None, ruta: str, genero: str | None):
    """Qué género guardar; `...` deja el que hay. Manda lo que la persona escribió; si no, el que ya tenía (por ejemplo, al importarla)."""
    if not previa or not previa.get("genero"):
        return genero
    if genero is None:   # está en `musica/`: solo se olvida el de otra carpeta de donde ya no se toma
        return None if Path(previa["ruta"]).is_absolute() else ...
    return ... if isinstance(genero, DeCarpeta) else genero


def reunir(cfg: dict, fuentes: list[dict] = ()) -> list[tuple[Path, str, str | None]]:
    """Canciones que hay: (archivo, ruta que se guarda, género). Las de fuera de `musica/` guardan su ruta completa: nunca se copian."""
    origen, extensiones = carpeta(cfg, "musica"), cfg["audio"]["extensiones"]
    r = {a.resolve(): (a, a.relative_to(origen).as_posix(), None) for a in (au.listar(origen, extensiones) if origen.exists() else [])}
    for f in fuentes:
        base = Path(f["ruta"])
        if base.is_dir():
            for a in au.listar(base, extensiones):
                partes = a.relative_to(base).parts
                r.setdefault(a.resolve(), (a, a.resolve().as_posix(), f["genero"] or DeCarpeta(partes[0] if len(partes) > 1 else base.resolve().name)))
        elif base.is_file() and base.suffix.lower() in extensiones:
            r.setdefault(base.resolve(), (base, base.resolve().as_posix(), f["genero"] or DeCarpeta(base.resolve().parent.name)))
    return list(r.values())


def genero_de(x: tuple) -> str:
    """El género de una canción de `reunir` que todavía no se analiza."""
    return str(x[2] or genero_guardado({"ruta": x[1]}))


def analizar(cfg: dict, maximo: int | None = None, perfil_pedido: str | None = None, repetir: bool = False, avisar=print,
             archivos: list[tuple[Path, str, str | None]] | None = None, completa: bool = False, paso=lambda *_: None) -> dict:
    """`completa`: también separa los instrumentos y mide la canción, para que quede lista para la fiesta.

    `paso(numero, total, ruta, etapa)` se llama antes de cada etapa: ritmo, capas y lista.
    `archivos` puede decidir sobre la marcha cuál sigue: solo se recorre una vez.
    """
    from dj_auto.analisis.beats import DetectorBeats
    from dj_auto.modelos import asegurar_beats

    archivos = reunir(cfg) if archivos is None else archivos
    if not archivos:
        avisar(f"No hay canciones en {carpeta(cfg, 'musica')}")
        return {"analizadas": 0, "listas": 0, "errores": []}

    perfil = elegir_perfil(cfg, perfil_pedido)
    limitar_equipo(perfil)
    avisar(f"Perfil {perfil.nombre}: modelo {perfil.modelo_beats} en {perfil.dispositivo}")
    version = version_analisis(cfg, perfil.modelo_beats)
    biblioteca, detector, separador = Biblioteca(carpeta(cfg, "biblioteca")), None, None
    fs, resumen = cfg["audio"]["frecuencia"], {"analizadas": 0, "listas": 0, "errores": []}
    archivos = archivos[:maximo] if maximo else archivos

    for n, (archivo, ruta, genero) in enumerate(archivos, 1):
        try:
            paso(n, len(archivos), ruta, "ritmo")
            id = au.huella_archivo(archivo)
            previa = biblioteca.leer(id)
            if previa and previa["modelo"] == version and not repetir:
                # La misma canción en dos carpetas: manda la de `musica/`
                antes = Path(previa["ruta"])
                if genero is None or antes.is_absolute() or not (carpeta(cfg, "musica") / antes).exists():
                    biblioteca.actualizar_ruta(id, ruta, _genero(previa, ruta, genero))
                resumen["listas"] += 1
            else:
                if not detector:
                    asegurar_beats(carpeta(cfg, "modelos"), avisar)
                detector = detector or DetectorBeats(perfil, carpeta(cfg, "modelos"), cfg["beats"])
                inicio = time.perf_counter()
                sonido = au.leer(archivo, fs, cfg["audio"]["duracion_minima_s"])
                beats = detector.analizar(sonido, fs)
                segundos = time.perf_counter() - inicio
                if len(beats.tiempos) < cfg["audio"]["beats_minimos"] or not beats.bpm:
                    raise au.ErrorAudio("casi no tiene golpes que seguir, así que no se puede mezclar a ritmo")
                # El WAV va primero: si falla, la canción no queda como lista con clics viejos
                if not completa:
                    generar_clics(cfg, {
                        "id": id, "ruta": ruta, "duracion": len(sonido) / fs, "tiempos": beats.tiempos,
                        "unos": beats.unos, "correcciones": previa["correcciones"] if previa else [],
                    }, sonido)
                biblioteca.guardar(id, ruta, len(sonido) / fs, version, beats, segundos)
                biblioteca.actualizar_ruta(id, ruta, _genero(previa, ruta, genero))
                resumen["analizadas"] += 1
                dudosa = min(beats.confianza_beat, beats.confianza_uno) < cfg["beats"]["confianza_minima"]
                avisar(f"{'DUDOSA' if dudosa else 'ok    '} {ruta}: {beats.bpm:.1f} BPM, confianza beat "
                       f"{beats.confianza_beat:.2f}, uno {beats.confianza_uno:.2f}, {segundos:.1f} s")
            if completa:
                from dj_auto.huella.cancion import preparar

                paso(n, len(archivos), ruta, "capas")
                _, separador = preparar(cfg, biblioteca.leer(id), perfil, separador)
                paso(n, len(archivos), ruta, "lista")
        except Exception as e:   # una canción rara no detiene a las demás
            resumen["errores"].append((ruta, str(e) or type(e).__name__))
            avisar(f"ERROR  {ruta}: {e}")
    avisar(f"{resumen['analizadas']} analizadas, {resumen['listas']} ya listas, {len(resumen['errores'])} con error")
    return resumen
