"""Motor de mentira para probar la ventana: habla el mismo protocolo, sin audio ni modelos. Anota las órdenes en un archivo."""

import json
import os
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


def latir():
    while True:
        if not mudo.is_set():
            if e["fase"] == "sonando" and not e["pausa"]:
                e["posicion"] += 0.05
            decir("estado", **e)
        time.sleep(0.05)


decir("biblioteca", canciones=CANCIONES)
decir("listo", perfil="basico", tarjeta=False)
threading.Thread(target=latir, daemon=True).start()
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
    elif orden == "igual":
        e["pedidos"] = [p | {"igual": True} if p["n"] == x["n"] else p for p in e["pedidos"]]
    elif orden == "antes":
        n_pedido += 1
        c = next(c for c in CANCIONES if c["id"] == x["id"])
        e["pedidos"] = [{"n": n_pedido, "nombre": f"{c['artista']} - {c['titulo']}", "estado": "buscando", "intentos": 0}, *e["pedidos"]]
    elif orden == "quitar":
        e["pedidos"] = [p for p in e["pedidos"] if p["n"] != x["n"]]
    elif orden == "siguiente":
        e |= {"votar": {"numero": 1, "a": e["cancion"]["nombre"], "b": CANCIONES[7]["nombre"], "tecnica": "eco y salida"}, "cancion": datos(CANCIONES[7]), "proxima": None}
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
