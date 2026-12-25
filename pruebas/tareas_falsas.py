"""Trabajos de mentira para probar la ventana: mismo protocolo que `app/tareas.py`, sin copiar, calcular ni descargar nada."""

import json
import os
import sys
import threading
import time


def decir(evento, **d):
    sys.stdout.write(json.dumps({"evento": evento} | d) + "\n")
    sys.stdout.flush()


def fin(motivo, **d):
    decir("fin", motivo=motivo, **d)
    os._exit(0)


x = json.loads(sys.stdin.readline())
threading.Thread(target=lambda: (sys.stdin.readline(), fin("cancelado")), daemon=True).start()
orden = x.pop("orden")
if orden == "mejoras":
    fin("listo", estado={"beats": True, "demucs": True, "songformer": False, "cuda": False, "tarjeta": "NVIDIA GeForce RTX 5070 Laptop GPU, 616.56"})
elif orden == "exportar":
    decir("progreso", n=0, total=3, cancion="", bytes=5.4 * 2**30)
    if "lento" in x["archivo"]:
        time.sleep(60)
    if "roto" in x["archivo"]:
        os._exit(7)
    fin("listo", archivo=x["archivo"], canciones=3, con_capas=0 if x["capas"] == "no" else 3, bytes=460 * 2**20)
elif orden == "importar":
    decir("progreso", n=1, total=2, cancion="Dos - Prueba", entro=True)
    fin("listo", nuevas=1, completadas=0, iguales=0, con_musica=0, sin_musica=1, errores=[{"cancion": "Uno - Otra", "texto": "está dañado"}])
elif orden == "edit":
    decir("progreso", n=0, total=len(x["canciones"]), etapa="base", cancion="")
    if x["ritmo"] == "salsa":
        fin("fallo", texto="Queda 1 canción y hacen falta 2 para un edit", descartadas=[{"nombre": "Uno - Lenta", "motivo": "su ritmo no se detectó con seguridad"}])
    fin("listo", archivos=[f"C:/edits/uno__s{x['semilla']}.wav", f"C:/edits/uno__s{x['semilla']}.mp3"], duracion_s=112.4, base="A - Rakata", canciones=["B - Dile", "C - Ginza"],
        descartadas=[{"nombre": "D - Rápida", "motivo": "va a 128 BPM y la base a 95: habría que cambiarla 12 % y el máximo es 8 %"}], aviso="")
elif orden == "maestros":
    decir("progreso", n=12, total=100, etapa="escucha", cancion="Boda", numero=1, de=2, hecho=600, partes=3600)
    decir("progreso", n=40, total=100, etapa="mide", cancion="Boda", numero=1, de=2, hecho=7, partes=21)
    if "lenta" in x["archivos"][0]:
        time.sleep(60)
    if "sin ritmo" in x["archivos"][0]:
        fin("listo", nuevas=0, cambios=0, errores=[["sin ritmo.mp3", "no se encontró un ritmo que seguir"]], resumen={"mezclas": 0, "cambios": 0})
    fin("listo", nuevas=2, cambios=33, errores=[], faltan=[["boda.mp3", "1:05 a 3:10"]], resumen={"mezclas": 2, "cambios": 33, "fundidos": 20})
elif orden == "instalar":
    decir("progreso", n=40, total=100, bytes=2**30, de=2.5 * 2**30)
    time.sleep(60)
