"""Motor de mentira para probar la ventana: habla el mismo protocolo, sin audio ni modelos. Anota las órdenes en un archivo."""

import base64
import json
import math
import os
import queue
import random
import sys
import threading
import time

ANOTA, CUANTAS = sys.argv[1], int(sys.argv[2])
GENEROS = ["Cumbia", "Reggaetón", "Salsa", "Merengue", "Bachata", "Electrónica"]
CANCIONES = [{"id": f"id{n}", "nombre": f"{n:03d} - Artista {n % 40} - Canción número {n}", "artista": f"Artista {n % 40}", "titulo": f"Canción número {n}",
              "genero": GENEROS[n % 6], "duracion": 180.0 + n % 90, "lista": n % 50 != 49} for n in range(CUANTAS)]
candado = threading.Lock()
e = {"fase": "listo", "pausa": False, "volumen": 0.8, "ritmo": "normal"}
mudo = threading.Event()


def decir(evento, **d):
    with candado:
        sys.stdout.write(json.dumps({"evento": evento} | d) + "\n")
        sys.stdout.flush()


def datos(c):
    return {k: c[k] for k in ("id", "nombre", "genero")}


def onda(id):
    """Una canción de mentira que se parece a una: entrada, estrofas, coros y final, con golpes en cada beat."""
    c, paso = next(c for c in CANCIONES if c["id"] == id), 0.04
    n, bpm = round(c["duracion"] / paso), 88 + int(id[2:]) % 30
    beat, capas = 60 / bpm, {k: bytearray(n) for k in ("bateria", "bajo", "melodia", "voz")}
    for i in range(n):
        s = i * paso
        golpe, compas = (s / beat) % 1, int(s / beat / 4)
        parte = "entrada" if compas < 6 else "final" if s > c["duracion"] - 14 else ("estrofa", "estrofa", "coro", "respiro")[(compas // 8) % 4]
        fuerza = {"entrada": (0.7, 0.2, 0.5, 0), "estrofa": (0.75, 0.6, 0.35, 0.6), "coro": (1, 0.9, 0.7, 1), "respiro": (0.1, 0.25, 0.7, 0.5), "final": (0.6, 0.4, 0.3, 0)}[parte]
        vibra = 0.75 + 0.25 * math.sin(s * 7.3) * math.sin(s * 2.1)
        canta = max(0.0, math.sin(s * 2 * math.pi / (beat * 8)) + 0.35) * (0.7 + 0.3 * math.sin(s * 11))
        for k, x in zip(capas, (math.exp(-golpe * 5), 0.4 + 0.6 * math.exp(-((golpe + 0.5) % 1) * 2), vibra, min(1.0, canta))):
            capas[k][i] = round(200 * x * fuerza[list(capas).index(k)])
    decir("onda", id=id, paso_s=paso, n=n, capas={k: base64.b64encode(v).decode() for k, v in capas.items()}, unos=[round(k * beat * 4, 3) for k in range(int(c["duracion"] / beat / 4))])


def platos():
    if e["fase"] not in ("sonando", "entrenando") or not e.get("cancion"):
        return []
    dura = lambda x: next(c["duracion"] for c in CANCIONES if c["id"] == x["id"])
    plato = lambda x, papel, pos, v: datos(x) | {"papel": papel, "posicion": round(pos, 3), "velocidad": v, "duracion": dura(x)}
    if m := e.get("mezcla"):
        va = tocado - mezcla_desde
        return [plato(m["de"], "sale", min(dura(m["de"]) - 15, 120) + va, 1.0), plato(m["a"], "entra", 21.8 + 1.04 * va, 1.04)]
    return [plato(e["cancion"], "suena", e["posicion"], 1.0)] + ([plato(e["proxima"], "sigue", 21.8, 0.0)] if e.get("proxima") else [])


tocado, mezcla_desde, mezcla_dura, tarda = 0.0, 0.0, 0.0, (0.0, 0.0)     # segundos de música; `tarda`: atraso al azar de cada estado
cola = queue.Queue()


def avanzar(pasa):
    """Lo que haría la música en ese rato."""
    global tocado, mezcla_dura
    if e["fase"] not in ("sonando", "entrenando") or e["pausa"] or "posicion" not in e:
        return
    tocado += pasa
    e["posicion"] += pasa
    e["tocado_s"] = round(tocado, 1)
    if e.get("proxima"):
        e["proxima"] = e["proxima"] | {"faltan": max(0.0, e["proxima"]["faltan"] - pasa)}
    if e.get("mezcla") and mezcla_dura:
        va = (tocado - mezcla_desde) / mezcla_dura
        e["mezcla"] = e["mezcla"] | {"avance": round(min(1.0, va), 3)}
        if va >= 1:
            a, mezcla_dura = e["mezcla"]["a"], 0.0
            e.update(cancion=a, posicion=21.8 + 1.04 * (tocado - mezcla_desde), mezcla=None, duracion=next(c["duracion"] for c in CANCIONES if c["id"] == a["id"]))


def latir():
    antes, toca = time.monotonic(), 0.0
    while True:
        ya = time.monotonic()
        avanzar(ya - antes)
        antes = ya
        if ya >= toca:
            toca = ya + (0.25 if tarda[1] else 0.05)
            cola.put((ya + random.uniform(*tarda), json.loads(json.dumps(e | {"platos": platos()}))))
        time.sleep(0.01)


def entregar():
    while True:
        cuando, estado = cola.get()
        time.sleep(max(0.0, cuando - time.monotonic()))
        if not mudo.is_set():
            decir("estado", **estado)


decir("biblioteca", canciones=CANCIONES)
decir("listo", perfil="basico", tarjeta=False)
threading.Thread(target=latir, daemon=True).start()
threading.Thread(target=entregar, daemon=True).start()
n_pedido, guardadas, parejas = 0, [], []
for linea in sys.stdin:
    x = json.loads(linea)
    with open(ANOTA, "a", encoding="utf-8") as f:
        f.write(json.dumps(x) + "\n")
    orden = x["orden"]
    if orden == "empezar":
        c = next(c for c in CANCIONES if x["inicio"] in (c["id"], c["genero"]))
        e |= {"fase": "sonando", "cancion": datos(c), "posicion": 0.0, "duracion": c["duracion"], "mezcla": None, "pedidos": [], "votar": None, "calculando": False, "apurado": False,
              "proxima": datos(CANCIONES[7]) | {"tecnica": "eco y salida", "faltan": 45.0, "pedido": False}, "ruta": [datos(c) for c in CANCIONES[10:15]]}
    elif orden == "pedir":
        n_pedido += 1
        c = next((c for c in CANCIONES if x.get("id", x.get("texto")) in (c["id"], c["genero"])), None)
        if c is None:
            decir("advertencia", codigo="no_existe", pedido=x.get("texto"))
            continue
        nombre = f"{c['artista']} - {c['titulo']}" if "id" in x else c["genero"]
        e["pedidos"] = [*e["pedidos"], {"n": n_pedido, "nombre": nombre, "estado": "espera", "intentos": 0}]
        decir("aviso", codigo="pedido", pedido=nombre, otro_tempo=False)
        if c["genero"] == "Bachata":
            e["pedidos"][-1]["intentos"] = 1
            decir("advertencia", codigo="no_mezcla", pedido=nombre, cancion="Artista 0 - Canción número 0", n=n_pedido, intentos=1,
                  recomendada="Artista 12 - Canción número 12", recomendada_id="id12")
    elif orden == "onda":
        onda(x["id"])
    elif orden == "mezclando":      # solo de las pruebas: deja la mezcla a medio camino
        mezcla_desde, mezcla_dura = tocado, 0.0
        e |= {"mezcla": {"de": e["cancion"], "a": datos(CANCIONES[7]), "tecnica": "fusión por pistas", "avance": 0.45}, "proxima": None}
    elif orden == "irregular":      # estados que llegan tarde y a destiempo, como con la PC ocupada
        tarda = x["de"], x["a"]
    elif orden == "mezclar":        # un cambio entero, que avanza solo
        mezcla_desde, mezcla_dura = tocado, x["dura"]
        e |= {"mezcla": {"de": e["cancion"], "a": datos(CANCIONES[x.get("a", 7)]), "tecnica": "fusión por pistas", "avance": 0.0}, "proxima": None}
    elif orden == "igual":
        e["pedidos"] = [p | {"igual": True} if p["n"] == x["n"] else p for p in e["pedidos"]]
    elif orden == "antes":
        n_pedido += 1
        c = next(c for c in CANCIONES if c["id"] == x["id"])
        e["pedidos"] = [{"n": n_pedido, "nombre": f"{c['artista']} - {c['titulo']}", "estado": "buscando", "intentos": 0}, *e["pedidos"]]
    elif orden == "quitar":
        e["pedidos"] = [p for p in e["pedidos"] if p["n"] != x["n"]]
    elif orden == "siguiente":
        e |= {"votar": {"numero": 1, "a": e["cancion"]["nombre"], "b": CANCIONES[7]["nombre"], "tecnica": "eco y salida"}, "cancion": datos(CANCIONES[7]), "proxima": None, "mezcla": None, "duracion": CANCIONES[7]["duracion"]}
    elif orden == "votar":
        e["votar"] = None
        decir("voto", numero=x["numero"], buena=x["buena"], a="", b="", comentario=x["comentario"])
    elif orden == "entrenar":
        e |= {"fase": "entrenando", "cancion": datos(CANCIONES[3]), "posicion": 0.0, "duracion": 50.0, "mezcla": None, "pedidos": [], "ruta": [], "calculando": True, "apurado": False,
              "votar": None, "proxima": datos(CANCIONES[4]) | {"tecnica": "inventada", "faltan": 12.0, "pedido": False}, "practica": {"numero": 1, "listas": 0, "espera": False, "agotada": False}}
    elif orden == "repetir":      # aquí hace que la unión termine: es lo que falta ver en la ventana
        e |= {"proxima": None, "votar": {"numero": 1, "a": CANCIONES[3]["nombre"], "b": CANCIONES[4]["nombre"], "tecnica": "inventada"}, "practica": e["practica"] | {"espera": True}}
    elif orden == "guardar":
        guardadas = [{"clave": "k1", "a": "Artista 3 - Canción número 3", "b": "Artista 4 - Canción número 4", "tecnica": "inventada", "fecha": "2026-12-24"}]
        decir("aviso", codigo="guardada", cancion=guardadas[0]["a"], pedido=guardadas[0]["b"])
        decir("guardadas", lista=guardadas)
    elif orden == "no_van":
        e["votar"] = None
        parejas = [{"ids": ["id3", "id4"], "a": "Artista 3 - Canción número 3", "b": "Artista 4 - Canción número 4"}]
        decir("aviso", codigo="no_van", cancion=parejas[0]["a"], pedido=parejas[0]["b"])
        decir("parejas", lista=parejas)
    elif orden in ("parejas", "si_van"):
        parejas = [p for p in parejas if p["ids"] != x.get("ids")]
        decir("parejas", lista=parejas)
    elif orden == "guardadas":
        decir("guardadas", lista=guardadas)
    elif orden == "olvidar":
        guardadas = [g for g in guardadas if g["clave"] != x["clave"]]
        decir("guardadas", lista=guardadas)
    elif orden in ("pausa", "seguir"):
        e["pausa"] = orden == "pausa"
    elif orden == "parar":
        e["fase"] = "listo"
    elif orden == "aprendido":
        decir("aprendido", votos=109, buenas=57, tecnicas=[{"nombre": "inventada", "buenas": 9, "total": 13}, {"nombre": "voz sobre ritmo", "buenas": 8, "total": 21}],
              recetas_buenas=9, recetas_malas=4, influencia=0.0, acierto=None, acierto_simple=None, probados=0, maestros="Mezclas de DJs: 2 (3,5 horas), con 41 canciones tuyas reconocidas y 33 cambios medidos.")
    elif orden == "aparatos":
        decir("aparatos", lista=["Speakers (Realtek(R) Audio)", "Parlante Bluetooth"], elegido=None)
    elif orden == "trabarse":
        mudo.set()
    elif orden == "morir":
        os._exit(9)
    elif orden == "cerrar":
        time.sleep(0.3)   # lo que tardaría en bajar el volumen
        decir("adios")
        os._exit(0)
