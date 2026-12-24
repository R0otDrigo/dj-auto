"""Lo que el usuario prefiere, sacado de sus votos. Con pocos votos se queda cerca del promedio."""

from __future__ import annotations

import json
import re

from dj_auto.config import carpeta


def votos(cfg: dict) -> dict[str, list[bool]]:
    """Votos de cada técnica: True es bueno."""
    archivo = carpeta(cfg, "evaluacion") / "escuchas.jsonl"
    if not archivo.exists():
        return {}
    ultimos = {}
    for linea in archivo.read_text("utf-8").splitlines():
        if linea.strip():
            x = json.loads(linea)
            ultimos[x["sesion"], x["archivo"]] = x["nota"] == "buena"
    if not ultimos:
        return {}
    salida: dict[str, list[bool]] = {}
    for (_, nombre), buena in ultimos.items():
        salida.setdefault(re.sub(r"^\d+-|\.wav$", "", nombre).replace("-", " "), []).append(buena)
    return salida


def por_tecnica(cfg: dict) -> dict[str, float]:
    """Probabilidad estimada de voto bueno para cada técnica ya votada. La clave "" es para las que no tienen votos."""
    v = votos(cfg)
    if not v:
        return {}
    prudencia = cfg.get("motor", {}).get("prudencia_votos", 6)  # votos imaginarios al promedio: evita que dos votos manden
    media = sum(sum(x) for x in v.values()) / sum(len(x) for x in v.values())
    return {"": media} | {t: (sum(x) + prudencia * media) / (len(x) + prudencia) for t, x in v.items()}


def curiosidad(cfg: dict, tecnica: str) -> float:
    """1 si nunca se votó, 0 con suficientes votos. Sin probar lo nuevo nunca se sabría si gusta."""
    return max(0.0, 1 - len(votos(cfg).get(tecnica, [])) / cfg.get("motor", {}).get("curiosidad_votos", 10))
