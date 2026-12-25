"""Página local con dos usos: opinar de nuestras mezclas y comparar a ciegas contra otro programa.

Para la prueba a ciegas, cada pareja es una carpeta en evaluacion/parejas/ con `nuestra.wav` y `rival.wav`.
El navegador nunca recibe cuál es cuál.
"""

from __future__ import annotations

import json
import secrets
import threading
from datetime import datetime
from math import comb
from pathlib import Path

import soundfile as sf

from dj_auto import diario, servidor
from dj_auto.analisis.volumen import lufs
from dj_auto.config import carpeta
from dj_auto.motor import aprender, guardadas

PAGINA = Path(__file__).with_name("evaluar.html")


def resultados(cfg: dict) -> str:
    votos = diario.leer(carpeta(cfg, "evaluacion") / "votos.jsonl")
    if not votos:
        return "Todavía no hay votos a ciegas"
    n, g = len(votos), sum(v["gana"] == "nuestra" for v in votos)
    azar = sum(comb(n, k) for k in range(g, n + 1)) / 2 ** n
    return (f"{g} de {n} a favor ({100 * g / n:.0f} %), {len({v['oyente'] for v in votos})} oyentes. "
            f"Por puro azar saldría igual o mejor el {100 * azar:.1f} % de las veces. Meta: 60 de 100.")


def crear_servidor(cfg: dict, puerto: int):
    ev, mz = carpeta(cfg, "evaluacion"), carpeta(cfg, "salidas") / "mezclas"
    candado, pendientes, volumenes = threading.Lock(), {}, {}

    def guardar(nombre: str, dato: dict) -> None:
        with candado:
            diario.anotar(ev / nombre, {"fecha": datetime.now().isoformat(timespec="seconds"), **dato})

    def volumen(archivo: Path) -> float:
        clave = (archivo, archivo.stat().st_mtime)
        if clave not in volumenes:
            volumenes[clave] = lufs(*sf.read(archivo, dtype="float32", always_2d=True))
        return volumenes[clave]

    def sesiones() -> list[dict]:
        ultimas = {(x["sesion"], x["archivo"]): x for x in diario.leer(ev / "escuchas.jsonl")}
        salida, ya = [], {x["clave"] for x in guardadas.leer(cfg)}
        for r in sorted(mz.glob("*/reporte.json"), key=lambda p: -p.stat().st_mtime):
            d = json.loads(r.read_text("utf-8"))
            if not d["mezclas"]:
                continue
            bajo = min(volumen(r.parent / m["archivo"]) for m in d["mezclas"])
            for m in d["mezclas"]:
                m["volumen"] = min(1.0, 10 ** ((bajo - volumen(r.parent / m["archivo"])) / 20))
                m["guardada"] = m.get("entera") in ya
                m["opinion"] = ultimas.get((r.parent.name, m["archivo"]))
            salida.append({"sesion": r.parent.name, "a": d["a"], "b": d["b"], "mezclas": d["mezclas"],
                           "completa": d.get("completa"), "canciones": d.get("canciones", [])})
        return salida

    def parejas() -> list[Path]:
        return sorted(p for p in (ev / "parejas").glob("*") if (p / "nuestra.wav").exists() and (p / "rival.wav").exists())

    def turno(oyente: str) -> dict:
        """Siguiente pareja que esta persona no votó, con orden al azar y volumen igualado."""
        hechas = {v["pareja"] for v in diario.leer(ev / "votos.jsonl") if v["oyente"] == oyente}
        quedan = [p for p in parejas() if p.name not in hechas]
        if not quedan:
            return {"quedan": 0}
        p = secrets.choice(quedan)
        orden = ["nuestra", "rival"] if secrets.randbits(1) else ["rival", "nuestra"]
        v = [volumen(p / f"{x}.wav") for x in orden]
        fichas = [secrets.token_urlsafe(9) for _ in orden]
        clave = secrets.token_urlsafe(9)
        pendientes[clave] = {"pareja": p.name, "orden": orden, "oyente": oyente, "fichas": dict(zip(fichas, orden))}
        return {"quedan": len(quedan), "clave": clave, "audios": [f"ciega/{clave}/{f}" for f in fichas],
                "volumen": [min(1.0, 10 ** ((min(v) - x) / 20)) for x in v]}

    def leer(ruta: str):
        if ruta == "/api/sesiones":
            return sesiones()
        if ruta == "/api/parejas":
            return {"parejas": len(parejas())}
        raise LookupError(ruta)

    def audio(ruta: str) -> Path | None:
        partes = ruta.split("/")
        if len(partes) == 3 and partes[0] == "ciega" and partes[1] in pendientes:
            p = pendientes[partes[1]]
            nombre = p["fichas"].get(partes[2])
            return ev / "parejas" / p["pareja"] / f"{nombre}.wav" if nombre else None
        if len(partes) == 3 and partes[0] == "mezcla" and all(x not in ("", ".", "..") and "\\" not in x and ":" not in x for x in partes):
            return mz / partes[1] / partes[2] if partes[2].endswith(".wav") else None
        return None

    def errores(datos: dict) -> list[dict]:
        return [{"segundo": round(float(e["segundo"]), 2), "nota": str(e.get("nota", ""))[:300],
                 **({"cual": int(e["cual"])} if "cual" in e else {})} for e in datos.get("errores", [])][:50]

    def cambiar(ruta: str, d: dict):
        if ruta == "/api/opinar":
            if d.get("nota") not in (*aprender.BUENAS, "mala"):
                raise ValueError("Elige Muy buena, Buena o Mala")
            if not audio(f"mezcla/{d.get('sesion')}/{d.get('archivo')}"):
                raise ValueError("Mezcla desconocida")
            x = {"sesion": d["sesion"], "archivo": d["archivo"], "nota": d["nota"],
                 "comentario": str(d.get("comentario", ""))[:1000], "errores": errores(d)}
            r = json.loads((mz / d["sesion"] / "reporte.json").read_text("utf-8"))
            m = next((m for m in r["mezclas"] if m["archivo"] == d["archivo"]), {})
            x |= aprender.marca_reservada(cfg, m, r)
            guardar("escuchas.jsonl", x)
            return x
        if ruta == "/api/guardar":
            if not audio(f"mezcla/{d.get('sesion')}/{d.get('archivo')}"):
                raise ValueError("Mezcla desconocida")
            r = json.loads((mz / d["sesion"] / "reporte.json").read_text("utf-8"))
            entera = next((m.get("entera") for m in r["mezclas"] if m["archivo"] == d["archivo"]), None)
            if not entera:
                raise ValueError("Esta mezcla es de antes de que se pudieran guardar")
            with candado:
                guardadas.copiar(cfg, mz / d["sesion"] / "enteras", entera)
            return {"guardada": True}
        if ruta == "/api/turno":
            oyente = str(d.get("oyente", "")).strip()[:40]
            if not oyente:
                raise ValueError("Escribe un nombre o apodo")
            return turno(oyente)
        if ruta == "/api/votar":
            p = pendientes.get(d.get("clave"))
            if not p or d.get("gana") not in (0, 1):
                raise ValueError("Ese turno ya no es válido")
            del pendientes[d["clave"]]
            lista = errores(d)
            for e in lista:
                e["cual"] = p["orden"][e["cual"]]
            guardar("votos.jsonl", {"pareja": p["pareja"], "oyente": p["oyente"], "gana": p["orden"][d["gana"]],
                                    "primera": p["orden"][0], "errores": lista})
            return {"guardado": True}
        raise LookupError(ruta)

    return servidor.crear(puerto, PAGINA, leer, audio, cambiar)
