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
from dj_auto.ficha import Biblioteca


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


def analizar(cfg: dict, maximo: int | None = None, perfil_pedido: str | None = None,
             repetir: bool = False, avisar=print) -> dict:
    from dj_auto.analisis.beats import DetectorBeats

    origen = carpeta(cfg, "musica")
    archivos = au.listar(origen, cfg["audio"]["extensiones"]) if origen.exists() else []
    if not archivos:
        avisar(f"No hay canciones en {origen}")
        return {"analizadas": 0, "listas": 0, "errores": []}

    perfil = elegir_perfil(cfg, perfil_pedido)
    limitar_equipo(perfil)
    avisar(f"Perfil {perfil.nombre}: modelo {perfil.modelo_beats} en {perfil.dispositivo}")
    version = version_analisis(cfg, perfil.modelo_beats)
    biblioteca, detector = Biblioteca(carpeta(cfg, "biblioteca")), None
    fs, resumen = cfg["audio"]["frecuencia"], {"analizadas": 0, "listas": 0, "errores": []}

    for archivo in archivos[:maximo]:
        relativa = archivo.relative_to(origen).as_posix()
        try:
            id = au.huella_archivo(archivo)
            previa = biblioteca.leer(id)
            if previa and previa["modelo"] == version and not repetir:
                biblioteca.actualizar_ruta(id, relativa)
                resumen["listas"] += 1
                continue
            detector = detector or DetectorBeats(perfil, carpeta(cfg, "modelos"), cfg["beats"])
            inicio = time.perf_counter()
            sonido = au.leer(archivo, fs, cfg["audio"]["duracion_minima_s"])
            beats = detector.analizar(sonido, fs)
            segundos = time.perf_counter() - inicio
            # El WAV va primero: si falla, la canción no queda como lista con clics viejos
            generar_clics(cfg, {
                "id": id, "ruta": relativa, "duracion": len(sonido) / fs, "tiempos": beats.tiempos,
                "unos": beats.unos, "correcciones": previa["correcciones"] if previa else [],
            }, sonido)
            biblioteca.guardar(id, relativa, len(sonido) / fs, version, beats, segundos)
            resumen["analizadas"] += 1
            dudosa = min(beats.confianza_beat, beats.confianza_uno) < cfg["beats"]["confianza_minima"]
            avisar(f"{'DUDOSA' if dudosa else 'ok    '} {relativa}: {beats.bpm:.1f} BPM, confianza beat "
                   f"{beats.confianza_beat:.2f}, uno {beats.confianza_uno:.2f}, {segundos:.1f} s")
        except (au.ErrorAudio, OSError, RuntimeError, ValueError) as e:
            resumen["errores"].append((relativa, str(e)))
            avisar(f"ERROR  {relativa}: {e}")
    avisar(f"{resumen['analizadas']} analizadas, {resumen['listas']} ya listas, {len(resumen['errores'])} con error")
    return resumen
