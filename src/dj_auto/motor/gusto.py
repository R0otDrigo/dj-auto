"""Lo que el usuario prefiere, sacado de sus votos. Con pocos votos se queda cerca del promedio."""

from __future__ import annotations

import re

from dj_auto import diario
from dj_auto.config import carpeta


_cache: dict[str, tuple] = {}


def _leer(cfg: dict) -> dict[tuple[str, str], str]:
    """La última nota de cada mezcla. No cuenta las parejas reservadas para la prueba a ciegas."""
    archivo = carpeta(cfg, "evaluacion") / "escuchas.jsonl"
    if not archivo.exists():
        return {}
    marca = archivo.stat().st_mtime_ns, archivo.stat().st_size
    if _cache.get(str(archivo), (None,))[0] == marca:   # se pregunta varias veces por cada pareja
        return _cache[str(archivo)][1]
    from dj_auto.motor.aprender import es_reservada, reservadas

    ultimos, aparte = {}, reservadas(cfg)
    for x in diario.leer(archivo):
        if not x.get("reservada") and not x.get("rescate") and not es_reservada(cfg, x, None, aparte):
            ultimos[x["sesion"], x["archivo"]] = x["nota"]
    _cache[str(archivo)] = marca, ultimos
    return ultimos


def _juntar(notas: dict[tuple[str, str], str]) -> dict[str, list[bool]]:
    from dj_auto.motor.aprender import BUENAS

    salida: dict[str, list[bool]] = {}
    for (_, nombre), nota in notas.items():
        salida.setdefault(re.sub(r"^\d+-|\.wav$", "", nombre).replace("-", " "), []).append(nota in BUENAS)
    return salida


def votos(cfg: dict) -> dict[str, list[bool]]:
    """Votos de cada técnica: True es bueno."""
    return _juntar(_leer(cfg))


def por_tecnica(cfg: dict) -> dict[str, float]:
    """Probabilidad estimada de voto bueno para cada técnica ya votada. La clave "" es para las que no tienen votos.

    Una muy buena vale por dos. Las mezclas entre géneros que nunca gustan juntos no cuentan: no fue culpa de la técnica.
    """
    from dj_auto.motor import estilos
    from dj_auto.motor.aprender import MUY_BUENA, recordar

    notas = _leer(cfg)
    if not notas:
        return {}
    ajenas = {(x["sesion"], x["archivo"]) for x in recordar(cfg) if estilos.culpa_de_la_pareja(cfg, x)}
    v = _juntar({k: n for k, n in notas.items() if k not in ajenas} or notas)
    for t, muy in _juntar({k: n for k, n in notas.items() if n == MUY_BUENA}).items():
        v[t] = v.get(t, []) + muy
    prudencia = cfg.get("motor", {}).get("prudencia_votos", 6)  # votos imaginarios al promedio: evita que dos votos manden
    media = sum(sum(x) for x in v.values()) / sum(len(x) for x in v.values())
    return {"": media} | {t: (sum(x) + prudencia * media) / (len(x) + prudencia) for t, x in v.items()}


def curiosidad(cfg: dict, tecnica: str) -> float:
    """1 si nunca se votó, 0 con suficientes votos. Sin probar lo nuevo nunca se sabría si gusta."""
    return max(0.0, 1 - len(votos(cfg).get(tecnica, [])) / cfg.get("motor", {}).get("curiosidad_votos", 10))
