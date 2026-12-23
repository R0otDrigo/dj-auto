"""De dos canciones a varios WAV con su reporte."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from dj_auto.config import carpeta, elegir_perfil, limitar_equipo
from dj_auto.ficha import Biblioteca
from dj_auto.huella.cancion import preparar
from dj_auto.motor.estirar import FS
from dj_auto.motor.mezclar import mezclar, tiempo


def buscar(fichas: list[dict], texto: str) -> dict:
    hay = [f for f in fichas if texto.lower() in f["ruta"].lower() or f["id"].startswith(texto)]
    if len(hay) != 1:
        raise ValueError(f"'{texto}' coincide con {len(hay)} canciones: {[Path(f['ruta']).stem for f in hay[:5]]}")
    return hay[0]


def ajuste_octava(a: dict, b: dict, limite: float) -> list[dict]:
    """Cuenta B a la mitad o al doble si así su tempo queda cerca del de A."""
    r = a["bpm"] / b["bpm"]
    if abs(r - 1) > limite:
        if abs(r * 2 - 1) <= limite:
            return [{"tipo": "mitad"}]
        if abs(r / 2 - 1) <= limite:
            return [{"tipo": "doble"}]
    return []


def cargar_pareja(cfg: dict, texto_a: str, texto_b: str, perfil):
    fichas = Biblioteca(carpeta(cfg, "biblioteca")).todas()
    fa, fb = buscar(fichas, texto_a), buscar(fichas, texto_b)
    if fa["id"] == fb["id"]:
        raise ValueError("Elige dos canciones distintas")
    a, separador = preparar(cfg, fa, perfil)
    b, _ = preparar(cfg, fb, perfil, separador, ajuste_octava(fa, fb, cfg["reglas"]["tempo_max"]))
    return a, b


def carpeta_libre(destino: Path, escuchas: Path) -> Path:
    """Una sesión con opiniones no se pisa: la siguiente se guarda como __v2, __v3..."""
    lineas = escuchas.read_text("utf-8").splitlines() if escuchas.exists() else []
    opinadas = {json.loads(x)["sesion"] for x in lineas if x.strip()}
    base, n = destino, 1
    while destino.name in opinadas:
        n += 1
        destino = base.with_name(f"{base.name}__v{n}")
    return destino


def probar(cfg: dict, texto_a: str, texto_b: str, perfil_pedido=None, semilla: int = 1, avisar=print) -> Path:
    from dj_auto.analisis.beats import DetectorBeats

    perfil = elegir_perfil(cfg, perfil_pedido)
    limitar_equipo(perfil)
    t0 = time.perf_counter()
    a, b = cargar_pareja(cfg, texto_a, texto_b, perfil)
    detector = DetectorBeats(perfil, carpeta(cfg, "modelos"), cfg["beats"])
    a.capas, b.capas  # leer del disco cuenta como preparación
    t1 = time.perf_counter()
    r = mezclar(a, b, cfg, detector, perfil.nombre, semilla, avisar=avisar)
    t2 = time.perf_counter()

    limpio = lambda s: re.sub(r"[^\w-]+", "-", s.split(" - ", 1)[-1]).strip("-")
    destino = carpeta(cfg, "salidas") / "mezclas" / f"{limpio(a.nombre)}__{limpio(b.nombre)}__s{semilla}"
    if perfil_pedido:
        destino = destino.with_name(destino.name + f"__{perfil.nombre}")
    destino = carpeta_libre(destino, carpeta(cfg, "evaluacion") / "escuchas.jsonl")
    destino.mkdir(parents=True, exist_ok=True)
    for viejo in destino.glob("*.wav"):
        viejo.unlink()
    mezclas = []
    for n, c in enumerate(r["elegidas"], 1):
        archivo = f"{n}-{limpio(c.tecnica.nombre)}.wav"
        sf.write(destino / archivo, c.medidas.pop("audio"), FS, subtype="PCM_16")
        mezclas.append({
            "archivo": archivo, "tecnica": c.tecnica.nombre, "descripcion": c.tecnica.descripcion, "beats": c.largo,
            "sale_a": tiempo(a, c.i), "entra_b": tiempo(b, c.j), "puntaje": round(c.puntaje, 3),
            "factores": {k: round(v, 2) for k, v in c.factores.items()}, "motivo": c.motivo, "medidas": c.medidas,
        })
    reporte = {
        "a": a.nombre, "b": b.nombre, "bpm": [round(float(x.huella["bpm"]), 1) for x in (a, b)],
        "perfil": perfil.nombre, "semilla": semilla, "generadas": r["generadas"], "renderizadas": r["renderizadas"],
        "segundos": {"cargar": round(t1 - t0, 1), "mezclar": round(t2 - t1, 1)},
        "mezclas": mezclas,
        "rechazadas": [{"tecnica": c.tecnica.nombre, "beats": c.largo, "sale_a": tiempo(a, c.i), "entra_b": tiempo(b, c.j),
                        "reglas": c.rotas} for c in r["rechazadas"]],
        "descartes": {k: v for k, v in r["descartes"].items() if v},
    }
    (destino / "reporte.json").write_text(json.dumps(reporte, ensure_ascii=False, indent=1, default=_simple), "utf-8")
    avisar(f"{len(mezclas)} mezclas en {destino} ({t2 - t1:.0f} s)")
    return destino


def _simple(x):
    if isinstance(x, np.generic):
        return x.item()
    raise TypeError(type(x))
