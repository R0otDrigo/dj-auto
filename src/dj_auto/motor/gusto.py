"""Lo que el usuario prefiere, sacado de sus votos. Con pocos votos se queda cerca del promedio."""

from __future__ import annotations

import json
import re

from dj_auto.config import carpeta

CURIOSIDAD = 0.6  # impulso a lo que casi no se ha votado; llega a cero con 10 votos
PRUDENCIA = 6  # votos imaginarios al promedio: evita que dos votos manden


def por_tecnica(cfg: dict) -> dict[str, float]:
    """Probabilidad estimada de voto bueno para cada técnica ya votada."""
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
    media = sum(ultimos.values()) / len(ultimos)
    votos: dict[str, list[bool]] = {}
    for (_, nombre), buena in ultimos.items():
        votos.setdefault(re.sub(r"^\d+-|\.wav$", "", nombre).replace("-", " "), []).append(buena)
    # Sin probar lo nuevo nunca se sabría si gusta
    return {"": media + CURIOSIDAD} | {
        t: (sum(v) + PRUDENCIA * media) / (len(v) + PRUDENCIA) + CURIOSIDAD * max(0, 1 - len(v) / 10) for t, v in votos.items()}
