"""Las parejas de canciones que la persona dijo que no van juntas.

Un voto malo no dice de quién fue la culpa: puede ser el efecto o que esas dos canciones no se llevan. Esto lo dice la persona, y desde ahí
el programa no las junta solo, no culpa al efecto y anota un punto en contra de esos dos géneros. Vale en los dos sentidos y se puede deshacer.
"""

from __future__ import annotations

import time
from pathlib import Path

from dj_auto import diario
from dj_auto.config import carpeta

_cache: dict[str, tuple] = {}


def archivo(cfg: dict) -> Path:
    return carpeta(cfg, "evaluacion") / "parejas.jsonl"


def marca(cfg: dict) -> tuple | None:
    """Cambia cuando cambia la lista: sirve para saber si algo calculado antes sigue valiendo."""
    p = archivo(cfg)
    return (p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else None


def leer(cfg: dict) -> dict[frozenset, dict]:
    """Las que siguen marcadas, de la más vieja a la más nueva, por los identificadores de sus dos canciones."""
    if "evaluacion" not in cfg.get("rutas", {}):
        return {}
    m, clave = marca(cfg), str(archivo(cfg))
    if m is None:
        return {}
    if _cache.get(clave, (None,))[0] != m:
        hay: dict[frozenset, dict] = {}
        for x in diario.leer(archivo(cfg)):
            hay.pop(frozenset(x["ids"]), None)
            if not x.get("quitada"):
                hay[frozenset(x["ids"])] = x
        _cache[clave] = m, hay
    return _cache[clave][1]


def no_van(cfg: dict, id_a: str, id_b: str) -> bool:
    return frozenset((id_a, id_b)) in leer(cfg)


def marcar(cfg: dict, paso: dict) -> None:
    """`paso`: un cambio que ya sonó, con los nombres y los identificadores de sus dos canciones."""
    if not no_van(cfg, *paso["ids"]):
        diario.anotar(archivo(cfg), {"fecha": time.strftime("%Y-%m-%dT%H:%M:%S"), "ids": list(paso["ids"]), "a": paso["a"], "b": paso["b"], "generos": list(paso.get("generos") or ())})


def quitar(cfg: dict, ids) -> bool:
    """La persona cambió de idea: pueden volver a sonar juntas."""
    if not no_van(cfg, *ids):
        return False
    diario.anotar(archivo(cfg), {"ids": list(ids), "quitada": True})
    return True


def del_voto(cfg: dict, voto: dict) -> bool:
    """`voto`: una línea de los votos. Los de antes no decían los identificadores: se comparan los nombres."""
    hay = leer(cfg)
    if voto.get("ids"):
        return frozenset(voto["ids"]) in hay
    return bool(voto.get("a") and voto.get("b")) and frozenset((voto["a"], voto["b"])) in {frozenset((x["a"], x["b"])) for x in hay.values()}
