"""Une lectura, análisis, ficha y clics."""

from __future__ import annotations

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
    biblioteca, detector = Biblioteca(carpeta(cfg, "biblioteca")), None
    fs, resumen = cfg["audio"]["frecuencia"], {"analizadas": 0, "listas": 0, "errores": []}

    for archivo in archivos[:maximo]:
        relativa = archivo.relative_to(origen).as_posix()
        try:
            id = au.huella_archivo(archivo)
            previa = biblioteca.leer(id)
            if previa and previa["modelo"] == perfil.modelo_beats and not repetir:
                biblioteca.actualizar_ruta(id, relativa)
                resumen["listas"] += 1
                continue
            detector = detector or DetectorBeats(perfil, carpeta(cfg, "modelos"), cfg["beats"])
            inicio = time.perf_counter()
            sonido = au.leer(archivo, fs, cfg["audio"]["duracion_minima_s"])
            beats = detector.analizar(sonido, fs)
            segundos = time.perf_counter() - inicio
            biblioteca.guardar(id, relativa, len(sonido) / fs, perfil.modelo_beats, beats, segundos)
            generar_clics(cfg, biblioteca.leer(id), sonido)
            resumen["analizadas"] += 1
            dudosa = min(beats.confianza_beat, beats.confianza_uno) < cfg["beats"]["confianza_minima"]
            avisar(f"{'DUDOSA' if dudosa else 'ok    '} {relativa}: {beats.bpm:.1f} BPM, confianza beat "
                   f"{beats.confianza_beat:.2f}, uno {beats.confianza_uno:.2f}, {segundos:.1f} s")
        except (au.ErrorAudio, OSError) as e:
            resumen["errores"].append((relativa, str(e)))
            avisar(f"ERROR  {relativa}: {e}")
    avisar(f"{resumen['analizadas']} analizadas, {resumen['listas']} ya listas, {len(resumen['errores'])} con error")
    return resumen
