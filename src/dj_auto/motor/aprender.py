"""Aprende solo de los votos, dentro de esta PC y sin internet.

Cada voto cambia dos cosas en la siguiente mezcla:
- Un modelo del gusto: probabilidad de que una mezcla guste según sus medidas. Solo influye en la medida en que haya
  acertado con votos que no había visto; si no supera al promedio por técnica, no se usa.
- Las recetas inventadas: las votadas buenas son padres de las nuevas y las malas se evitan.
Si la persona dijo que esas dos canciones no van juntas (`parejas.py`), la mala no cuenta contra la técnica ni la receta.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from dj_auto import diario
from dj_auto.config import carpeta

FACTORES = ("ritmo", "armonia", "frase", "energia", "voz", "hit", "ambiente")
# Las que ya no se usan siguen aquí: sus votos todavía enseñan qué no gusta
TECNICAS = ("eco y salida", "loop que se acorta", "cambio de bajo", "corte en el uno", "voz sobre ritmo", "inventada", "puente con eco", "misma palabra",
            "fusión por pistas", "fusión con la voz de A", "relevo de bases", "caída en el uno")
CUERPO = ("opaco_s", "vacio_s", "dura_s", "bateria_db", "salto_tempo", "frase_cortada_a_s", "frase_cortada_b_s")   # lo que se siente al oír; los votos viejos se midieron después
MINIMO = 30        # votos para empezar a probar el modelo
RECIENTES = 1000   # aprende de los últimos votos: el gusto cambia y el costo no crece con los años
EXAMENES = 30      # veces que se examina, como mucho
MUY_BUENA, BUENAS = "muy buena", ("buena", "muy buena")   # lo que se guarda en cada voto
PARIENTES = 60     # recetas buenas y malas que pueden ser padres
BASE = Path(__file__).with_name("base_votos.jsonl")   # lo ya entrenado, que viene con el programa: notas y medidas, sin canciones ni comentarios
_cache: dict[str, tuple] = {}


def ejemplo(m: dict) -> dict:
    """Lo que hace falta recordar de una mezcla. Sirve igual para un reporte guardado y para una candidata nueva."""
    med = m["medidas"]
    return {"tecnica": m["tecnica"], "beats": m["beats"], "factores": {k: float(m["factores"].get(k, 0.5)) for k in FACTORES},
            "separacion_ms": float(med["separacion_ms"]), "salto_db": float(med["salto_db"]),
            "voces": float(med["voces_juntas_beats"]), **{k: float(med[k]) for k in CUERPO if med.get(k) is not None},
            **{k: float(m["factores"][k]) for k in ("oficio", "ancla") if m["factores"].get(k) is not None}, "receta": med.get("receta") or {},
            **({"generos": m["generos"]} if "generos" in m else {})}


def de_candidata(c) -> dict:
    return ejemplo({"tecnica": c.tecnica.nombre, "beats": c.largo, "factores": c.factores, "medidas": c.medidas})


def reservadas(cfg: dict) -> set[frozenset]:
    """Las parejas de la prueba a ciegas, por nombre y por identificador. Sus votos se guardan, pero nunca enseñan: si no, la prueba no probaría nada."""
    p = carpeta(cfg, "evaluacion") / "parejas_prueba.json"
    parejas = json.loads(p.read_text("utf-8"))["parejas"] if p.exists() else []
    return {frozenset(x[k + c] for c in "ab") for x in parejas for k in ("nombre_", "") if k + "a" in x}


def es_reservada(cfg: dict, m: dict, de: dict | None = None, aparte: set[frozenset] | None = None) -> bool:
    """`m`: una mezcla o un voto. El identificador manda: sigue siendo el mismo aunque se cambie el nombre del archivo."""
    lee = lambda k: m.get(k, (de or {}).get(k))
    return not (reservadas(cfg) if aparte is None else aparte).isdisjoint({frozenset((lee("a"), lee("b"))), frozenset(lee("ids") or ())})


def marca_reservada(cfg: dict, m: dict, de: dict | None = None) -> dict:
    """Va dentro del voto: así no enseña aunque después se borre el audio o el reporte. Un rescate tampoco enseña: no era una mezcla elegida."""
    return ({"reservada": True} if es_reservada(cfg, m, de) else {}) | ({"rescate": True} if m.get("rescate") else {})


def _generos(cfg: dict, m: dict, de: dict, biblioteca: dict) -> list[str] | None:
    """Los géneros de una mezcla guardada. Los reportes viejos solo traen los nombres."""
    if m.get("generos"):
        return m["generos"]
    if not biblioteca and "biblioteca" in cfg["rutas"]:
        from dj_auto.ficha import Biblioteca, genero

        for f in Biblioteca(carpeta(cfg, "biblioteca")).todas():
            biblioteca[f["id"]] = biblioteca[Path(f["ruta"]).stem] = genero(f)
    ids, nombres = m.get("ids") or (None, None), (m.get("a", de.get("a")), m.get("b", de.get("b")))
    r = [biblioteca.get(i) or biblioteca.get(n) for i, n in zip(ids, nombres)]
    return r if all(r) else None


def empezar_con_base(cfg: dict) -> int:
    """Quien abre el programa por primera vez parte de lo ya entrenado, y sus votos se suman. Si ya hay votos en esta PC no se toca nada."""
    votos = carpeta(cfg, "evaluacion") / "escuchas.jsonl"
    if votos.exists() or not cfg["motor"].get("votos_de_base", True):
        return 0
    x = diario.leer(BASE)
    if x:
        diario.anotar(votos.with_name("aprendizaje.jsonl"), *({k: y[k] for k in ("sesion", "archivo", "mezcla")} for y in x))
        temporal = votos.with_suffix(".tmp")      # aparece entero o no aparece: un corte de luz no deja la base a medias
        temporal.unlink(missing_ok=True)
        diario.anotar(temporal, *({"sesion": y["sesion"], "archivo": y["archivo"], "nota": y["nota"], "comentario": "", "errores": [], "base": True} for y in x))
        temporal.replace(votos)
    return len(x)


def de_base(cfg: dict) -> int:
    """Cuántos de los votos guardados venían con el programa."""
    return sum(bool(x.get("base")) for x in diario.leer(carpeta(cfg, "evaluacion") / "escuchas.jsonl"))


def recordar(cfg: dict) -> list[dict]:
    """Votos con las medidas de su mezcla, en orden. Copia lo nuevo a un archivo propio: borrar los audios no borra lo aprendido."""
    ev = carpeta(cfg, "evaluacion")
    votos, memoria = ev / "escuchas.jsonl", ev / "aprendizaje.jsonl"
    if not votos.exists():
        return []
    from dj_auto.motor import parejas

    marca = votos.stat().st_mtime_ns, votos.stat().st_size, parejas.marca(cfg)
    if _cache.get(str(ev), (None,))[0] == marca:
        return _cache[str(ev)][1]
    guardados = {(x["sesion"], x["archivo"]): x["mezcla"] for x in diario.leer(memoria)}
    notas, aparte, no_van = {}, reservadas(cfg), set()
    for x in diario.leer(votos):
        clave = x["sesion"], x["archivo"]
        if x.get("reservada") or x.get("rescate") or es_reservada(cfg, x, None, aparte):
            continue
        notas.pop(clave, None)   # un voto cambiado cuenta como el más reciente
        notas[clave] = x["nota"]
        if parejas.del_voto(cfg, x):
            no_van.add(clave)
    nuevos, reportes, biblioteca = [], {}, {}
    if "salidas" in cfg["rutas"]:
        for s, a in notas:
            if "generos" in guardados.get((s, a), ()):
                continue
            if s not in reportes:
                r = carpeta(cfg, "salidas") / "mezclas" / s / "reporte.json"
                todo = json.loads(r.read_text("utf-8")) if r.exists() else {"mezclas": []}
                reportes[s] = {m["archivo"]: m | {"generos": _generos(cfg, m, todo, biblioteca)} for m in todo["mezclas"] if not es_reservada(cfg, m, todo, aparte)}
            if a in reportes[s]:
                # Lo que ya estaba guardado manda: solo se le agregan los géneros, que antes no se anotaban
                guardados[s, a] = guardados.get((s, a)) or ejemplo(reportes[s][a])
                guardados[s, a] = guardados[s, a] | {"generos": reportes[s][a]["generos"]}
                nuevos.append({"sesion": s, "archivo": a, "mezcla": guardados[s, a]})
    if nuevos:
        diario.anotar(memoria, *nuevos)
    r = [guardados[k] | {"sesion": k[0], "archivo": k[1], "buena": v in BUENAS, "muy": v == MUY_BUENA, "no_van": k in no_van} for k, v in notas.items() if k in guardados]
    _cache[str(ev)] = marca, r, {}
    return r


def votar_en_vivo(cfg: dict, sesion: str, numero: int, paso: dict, buena: bool, comentario: str = "", muy: bool = False) -> None:
    """Guarda el voto de una transición que acaba de sonar. No hay audio ni reporte: se guardan sus medidas."""
    ev = carpeta(cfg, "evaluacion")
    marca = marca_reservada(cfg, paso)
    clave = {"sesion": sesion, "archivo": f"{numero}-{paso['tecnica'].replace(' ', '-')}.wav"}
    if not marca:
        diario.anotar(ev / "aprendizaje.jsonl", clave | {"mezcla": ejemplo(paso)})
    diario.anotar(ev / "escuchas.jsonl", {"fecha": time.strftime("%Y-%m-%dT%H:%M:%S")} | clave | {
        "nota": MUY_BUENA if buena and muy else "buena" if buena else "mala", "comentario": comentario.strip(), "errores": [], "a": paso["a"], "b": paso["b"], "ids": list(paso.get("ids") or ())} | marca)


def _rasgos(xs: list[dict]) -> np.ndarray:
    """Números comparables entre sí: casi todos quedan entre -1 y 1."""
    filas = []
    for x in xs:
        capas = np.array(x["receta"].get("capas") or np.zeros((4, 1))) / 3
        doble = float((capas[1] * capas[2]).mean()) if x["receta"] else 0.0   # melodía de A sobre batería de B
        filas.append([2 * x["factores"].get(k, 0.5) - 1 for k in FACTORES] + [float(x["tecnica"] == t) for t in TECNICAS]
                     + [x["beats"] / 16 - 1, x["separacion_ms"] / 10 - 1, abs(x["salto_db"]) / 2 - 1, x["voces"] - 0.5, doble,
                        min(2.0, x.get("opaco_s", 0.0) / 2), min(2.0, x.get("vacio_s", 0.0)), float(x.get("dura_s", 12) < 2),
                        float(np.clip(x.get("bateria_db", 0.0) / 6, -1, 1.5)), min(2.0, x.get("salto_tempo", 0.02) / 0.08), 2 * x.get("oficio", 0.5) - 1,
                        2 * x.get("ancla", 0.5) - 1])
    return np.nan_to_num(np.array(filas, float))


def _ajustar(X: np.ndarray, y: np.ndarray, freno: float) -> np.ndarray:
    """Regresión logística con freno: con pocos votos los pesos se quedan cerca de cero."""
    Z = np.c_[X, np.ones(len(X))]
    w, F = np.zeros(Z.shape[1]), np.diag([freno] * X.shape[1] + [0.05])
    for _ in range(25):
        p = 1 / (1 + np.exp(-np.clip(Z @ w, -30, 30)))
        paso = np.linalg.solve((Z * (p * (1 - p))[:, None]).T @ Z + F, Z.T @ (y - p) - F @ w)
        w += paso
        if np.abs(paso).max() < 1e-6:
            break
    return w


def _predecir(w: np.ndarray, X: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(np.c_[X, np.ones(len(X))] @ w, -30, 30)))


def _promedio(antes: list[dict], xs: list[dict]) -> np.ndarray:
    """La referencia a vencer: cuánto gusta cada técnica."""
    media = np.mean([x["buena"] for x in antes])
    votos: dict[str, list] = {}
    for x in antes:
        votos.setdefault(x["tecnica"], []).append(x["buena"])
    return np.array([(sum(g := votos.get(x["tecnica"], [])) + 6 * media) / (len(g) + 6) for x in xs])


def _examinar(datos: list[dict], freno: float) -> dict:
    """Pasa por las sesiones en orden: predice cada una solo con lo votado antes, como en la vida real."""
    sesiones = list(dict.fromkeys(x["sesion"] for x in datos))
    # Con muchas sesiones se juntan en grupos: el examen cuesta lo mismo con 200 votos que con 20 000
    grupo = {s: k * min(EXAMENES, len(sesiones)) // len(sesiones) for k, s in enumerate(sesiones)}
    datos = sorted(datos, key=lambda x: grupo[x["sesion"]])
    g, X = np.array([grupo[x["sesion"]] for x in datos]), _rasgos(datos)
    voto = np.array([x["buena"] for x in datos], float)
    y, modelo, base, nada = [], [], [], []
    for k in np.unique(g):
        n, m = np.searchsorted(g, [k, k + 1])
        if n < 20 or voto[:n].min() == voto[:n].max():
            continue
        y += list(voto[n:m])
        modelo += list(_predecir(_ajustar(X[:n], voto[:n], freno), X[n:m]))
        base += list(_promedio(datos[:n], datos[n:m]))
        nada += [voto[:n].mean()] * (m - n)
    if len(y) < 10:
        return {"probados": len(y), "mejora": 0.0, "confianza": 0.0}
    y, modelo, base, nada = np.array(y, float), np.array(modelo), np.array(base), np.array(nada)
    error = lambda p: -(y * np.log(np.clip(p, 0.01, 1)) + (1 - y) * np.log(np.clip(1 - p, 0.01, 1)))
    if error(nada).mean() < error(base).mean():       # si la técnica no dice nada, hay que ganarle a no decir nada
        base = nada
    d = error(base) - error(modelo)
    seguro = float(d.mean() / (d.std(ddof=1) / np.sqrt(len(d)) + 1e-9))   # cuántas veces supera a su propia duda
    return {"probados": len(y), "mejora": round(float(d.mean()), 4), "seguridad": round(seguro, 2),
            "acierto_modelo": round(float(((modelo > 0.5) == y).mean()), 3), "acierto_promedio": round(float(((base > 0.5) == y).mean()), 3),
            "confianza": float(np.clip(seguro / 2, 0, 1)) if d.mean() > 0 else 0.0}


def modelo(cfg: dict) -> tuple[np.ndarray | None, dict]:
    """El modelo con todos los votos y su examen. Se rehace solo cuando hay votos nuevos."""
    from dj_auto.motor import estilos

    todos = recordar(cfg)
    datos = [x for x in todos[-RECIENTES:] if not estilos.culpa_de_la_pareja(cfg, x)]
    if len(datos) < MINIMO or len({x["buena"] for x in datos}) < 2:
        return None, {"votos": len(todos), "confianza": 0.0}
    guardado = _cache[str(carpeta(cfg, "evaluacion"))][2]
    if "modelo" not in guardado:
        freno = cfg.get("motor", {}).get("freno_aprendizaje", 4.0)
        pesan = datos + [x for x in datos if x["muy"]]      # una muy buena vale por dos
        guardado["modelo"] = (_ajustar(_rasgos(pesan), np.array([x["buena"] for x in pesan], float), freno),
                              {"votos": len(todos)} | _examinar(datos, freno))
    return guardado["modelo"]


def ajustar_gusto(cfg: dict, c) -> None:
    """Mezcla lo que gusta la técnica con lo que el modelo opina de esta mezcla en particular."""
    w, examen = modelo(cfg)
    k = examen["confianza"]
    if w is not None and k > 0:
        c.factores["gusto"] = (1 - k) * c.factores.get("gusto", 0.5) + k * float(_predecir(w, _rasgos([de_candidata(c)]))[0])


# --- Recetas que evolucionan ---

def _separar(cfg: dict, votos: list[dict], que) -> tuple[list[dict], list[dict]]:
    """Lo bueno y lo malo que dejó cada voto. Lo muy bueno va dos veces, y lo malo de dos géneros que no combinan no es culpa de la receta."""
    from dj_auto.motor import estilos

    buenos = [que(x) for x in votos if x["buena"] for _ in range(1 + x["muy"])]
    return buenos[-PARIENTES:], [que(x) for x in votos if not x["buena"] and not estilos.culpa_de_la_pareja(cfg, x)][-PARIENTES:]


def familia(cfg: dict) -> tuple[list[dict], list[dict]]:
    """Recetas votadas buenas y malas."""
    return _separar(cfg, [x for x in recordar(cfg) if x["receta"].get("capas")], lambda x: x["receta"])


def planes(cfg: dict, sobre: bool) -> tuple[list[dict], list[dict]]:
    """Planes de fusión votados buenos y malos, con sus adornos. `sobre`: los que llevan la voz de A."""
    r = [x for x in recordar(cfg) if x["receta"].get("plan") and bool(x["receta"].get("sobre")) == sobre]
    return _separar(cfg, r, lambda x: x["receta"]["plan"] | {k: x["receta"].get(k) for k in ("filtro", "remate", "eco", "aire")})


def al_largo(capas, n: int) -> np.ndarray:
    """La misma receta contada en `n` compases."""
    v = np.array(capas, int)
    return v[:, np.round(np.linspace(0, v.shape[1] - 1, n)).astype(int)]


def heredar_pesos(buenas: list[dict], base: np.ndarray, azar) -> np.ndarray:
    """Criterio para juzgar recetas: hijo de uno que gustó, con cambios pequeños. A veces nace de cero para descubrir algo nuevo."""
    # Las recetas viejas no tienen los criterios nuevos: esos nacen con su valor normal
    con = [np.r_[r["pesos"], base[len(r["pesos"]):]] for r in buenas if 0 < len(r.get("pesos", ())) <= len(base)]
    if not con or azar.random() < 1 / (1 + 0.5 * len(con)):
        return base * azar.uniform(0.6, 1.5, len(base))
    return np.clip(np.array(con[int(azar.integers(len(con)))]) * np.exp(azar.normal(0, 0.15, len(base))), 0.4 * base, 2.2 * base)


def sortear(opciones: tuple, clave: str, inicial: tuple, buenas: list[dict], malas: list[dict], azar) -> str:
    """Prueba más lo que gusta sin dejar de probar el resto (muestreo de Thompson)."""
    cuenta = lambda rs, o: sum(r.get(clave) == o for r in rs)
    if not buenas and not malas:
        return str(azar.choice(opciones, p=inicial))
    notas = [p * azar.beta(2 + cuenta(buenas, o), 2 + cuenta(malas, o)) for o, p in zip(opciones, inicial)]
    return str(azar.choice(opciones, p=np.array(notas) / sum(notas)))


def resumen(cfg: dict) -> str:
    _, e = modelo(cfg)
    b, m = familia(cfg)
    base = f" ({n} venían con el programa)" if (n := de_base(cfg)) else ""
    r = [f"{e['votos']} votos recordados{base}. Recetas inventadas: {len(b)} buenas y {len(m)} malas."]
    if "acierto_modelo" in e:
        r.append(f"Examen con {e['probados']} votos que no había visto: el modelo acierta {e['acierto_modelo']:.0%}; "
                 f"el promedio por técnica, {e['acierto_promedio']:.0%}.")
    r.append(f"Influencia del modelo al elegir: {e['confianza']:.0%}." if e["confianza"] else
             "El modelo todavía no influye: no supera al promedio por técnica. Las recetas sí evolucionan.")
    return "\n".join(r)
