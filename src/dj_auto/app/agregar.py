"""Prepara música nueva en un proceso aparte, despacio y sin estorbar a la que suena. Solo lee los archivos originales.

Cuenta su avance en líneas JSON: revisando, hay (qué falta de cada género), progreso (con la etapa), espera, y fin con los errores.
Mientras trabaja acepta dos órdenes: `primero` (un género) y `cuantas` (0 es todas).
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import Counter
from pathlib import Path

from dj_auto import ajustes, canal, config


class Conocidos:
    """El identificador de una canción sale de leerla entera. Si el archivo no cambió de tamaño ni de fecha, se recuerda."""

    def __init__(self, base: Path):
        self.archivo, self.vistos = base / "archivos.json", {}
        try:
            self.antes = json.loads(self.archivo.read_text("utf-8"))
        except (OSError, ValueError):
            self.antes = {}

    def id(self, ruta: Path) -> str:
        from dj_auto import audio

        s, clave = ruta.stat(), str(ruta.resolve())
        x = self.antes.get(clave)
        self.vistos[clave] = x if x and x[:2] == [s.st_size, s.st_mtime_ns] else [s.st_size, s.st_mtime_ns, audio.huella_archivo(ruta)]
        return self.vistos[clave][2]

    def fallo(self, ruta: Path) -> bool:
        """No se pudo preparar la vez pasada y el archivo sigue igual."""
        return len(self.vistos.get(str(ruta.resolve()), ())) > 3

    def anotar(self, dadas: list[Path], fallidas: list[Path]) -> None:
        for r in dadas:
            if (x := self.vistos.get(str(r.resolve()))) is not None:
                x[3:] = [True] if r in fallidas else []
        self.guardar()

    def guardar(self) -> None:
        temporal = self.archivo.with_suffix(f".{os.getpid()}.tmp")
        temporal.write_text(json.dumps(self.vistos, ensure_ascii=False), "utf-8")
        temporal.replace(self.archivo)


class Cola:
    """Qué canción se prepara ahora. Se decide de a una: la persona puede cambiar de idea a mitad de camino.

    Va primero el género que eligió. Si no eligió, unas pocas de cada uno, empezando por el que menos tiene listo:
    así pronto se puede tocar cualquiera sin esperar a que esté toda la música.
    """

    def __init__(self, faltan: list, listas: list, vuelta: int, primero: str = "", cuantas: int = 0, recien=lambda x: False, fallo=lambda x: False):
        """`recien(x)`: es de la carpeta que la persona acaba de elegir. `fallo(x)`: ya falló antes, va al final de todas."""
        self.vuelta, self.primero, self.cuantas, self.total, self.dadas = vuelta, primero, cuantas, len(faltan), 0
        self.por: dict[str, list] = {}
        self.nombres: dict[str, str] = {}
        for x in sorted(faltan, key=lambda x: (fallo(x), not recien(x))):
            self.por.setdefault(self._clave(x), []).append(x)
        self.recien, self.fallo, self.salieron, self.orden = recien, fallo, [], {g: n for n, g in enumerate(self.por)}
        self.listas = Counter(self._clave(x) for x in listas)

    def _clave(self, x: tuple) -> str:
        from dj_auto.ficha import plano
        from dj_auto.proceso import genero_de

        g = genero_de(x)
        self.nombres.setdefault(plano(g), g)
        return plano(g)

    def __len__(self) -> int:
        """Las que se van a preparar en total esta vez."""
        return max(self.dadas, min(self.total, self.cuantas or self.total))

    def __iter__(self):
        from dj_auto.ficha import plano

        while self.dadas < len(self):
            hay = [g for g, x in self.por.items() if x]
            quiere = plano(self.primero)
            g = quiere if quiere and quiere in hay else min(hay, key=lambda g: (
                self.fallo(self.por[g][0]), not self.recien(self.por[g][0]), self.listas[g] // self.vuelta, self.orden[g]))
            self.dadas += 1
            self.listas[g] += 1
            self.salieron.append(self.por[g].pop(0))
            yield self.salieron[-1]

    def generos(self) -> list[dict]:
        return [{"genero": self.nombres[g], "faltan": len(self.por.get(g, ())), "listas": self.listas[g]} for g in sorted(self.nombres)]

    def oir(self, lineas) -> None:
        """Los cambios de idea llegan por la entrada, mientras se trabaja."""
        for linea in lineas:
            try:
                x = json.loads(linea)
                if x["orden"] == "primero":
                    self.primero = str(x["genero"])
                elif x["orden"] == "cuantas":
                    self.cuantas = self.dadas + int(x["n"]) if x["n"] else 0
            except (ValueError, KeyError, TypeError) as e:
                print(f"Orden que no se entiende {linea.strip()[:100]}: {e}")


def pendientes(cfg: dict, archivos: list, avisar=lambda n, total: None, conocidos: Conocidos | None = None) -> tuple[list, list]:
    """Separa las canciones que ya están listas de las que faltan."""
    from dj_auto.ficha import Biblioteca, sirve
    from dj_auto.proceso import version_analisis

    base = config.carpeta(cfg, "biblioteca")
    b, listas, faltan = Biblioteca(base), [], []
    conocidos = conocidos or Conocidos(base)
    versiones = {version_analisis(cfg, p["modelo_beats"]) for p in cfg["perfiles"].values()}
    for n, x in enumerate(archivos, 1):
        avisar(n, len(archivos))
        try:
            id = conocidos.id(x[0])
            f = b.leer(id)
            (listas if f and f["modelo"] in versiones and sirve(base / id) else faltan).append(x)
        except OSError:
            faltan.append(x)   # al analizarla se explica el problema
    try:
        conocidos.guardar()
    except OSError as x:
        print(f"No se pudo recordar qué archivos ya se leyeron: {x}")
    return listas, faltan


def ceder_el_paso(cfg: dict, con_torch: bool = True) -> None:
    """Prioridad baja y solo los últimos núcleos: los primeros quedan para la música y la ventana."""
    import psutil

    yo, n = psutil.Process(), cfg["app"]["hilos_agregar"]
    if hasattr(psutil, "IDLE_PRIORITY_CLASS"):
        yo.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    elif yo.nice() < 10:
        yo.nice(10)
    nucleos = yo.cpu_affinity()
    if len(nucleos) > n:
        yo.cpu_affinity(nucleos[-n:])
    os.environ["DJ_AUTO_UN_PROCESO"] = "1"
    if con_torch:
        import torch

        torch.set_num_threads(min(n, len(nucleos)))


class Memoria:
    """Sin memoria libre, Windows se traba. Antes de cada canción se espera; en plena canción, se corta."""

    def __init__(self, cfg: dict, emitir):
        import psutil

        self.libre = lambda: psutil.virtual_memory().available / 2**30
        total = psutil.virtual_memory().total / 2**30
        # En una PC con poca memoria los límites bajan en proporción: si no, nunca empezaría
        self.pide, self.minima, self.emitir = min(cfg["app"]["ram_agregar_gb"], 0.3 * total), min(cfg["app"]["ram_minima_gb"], 0.12 * total), emitir
        threading.Thread(target=self._mirar, daemon=True).start()

    def esperar(self) -> None:
        while self.libre() < self.pide:
            self.emitir("espera")
            time.sleep(3)

    def _mirar(self) -> None:
        while True:
            if self.libre() < self.minima:
                self.emitir("fin", motivo="memoria", errores=[])
                self.emitir.vaciar()
                os._exit(3)
            time.sleep(0.3)


def correr(padre: int | None = None, primero: str = "", cuantas: int = 0) -> None:
    entrada, salida = canal.abrir("agregar")
    canal.atar_hijos()
    if padre:
        canal.seguir_a(padre, lambda: os._exit(0))
    emitir = canal.Canal(salida, lambda: os._exit(0))
    cfg = config.cargar()
    puestos = ajustes.aplicar(cfg)
    try:
        ceder_el_paso(cfg)
        from dj_auto.analisis import estructura, palabras
        from dj_auto.ficha import Biblioteca
        from dj_auto.proceso import analizar, reunir

        memoria = Memoria(cfg, emitir)
        todas = reunir(cfg, puestos["fuentes"])
        ultima = Path(puestos["fuentes"][0]["ruta"]) if puestos["fuentes"] else None   # la que la persona acaba de elegir va primero
        recien = lambda x: ultima is not None and (Path(x[1]) == ultima or Path(x[1]).is_relative_to(ultima))
        conocidos = Conocidos(config.carpeta(cfg, "biblioteca"))
        listas, faltan = pendientes(cfg, todas, lambda n, total: n % 10 and n < total or emitir("revisando", n=n, total=total), conocidos)
        analizar(cfg, archivos=listas) if listas else None   # solo actualiza carpeta y género
        cola = Cola(faltan, listas, cfg["app"]["vuelta_generos"], primero, cuantas, recien, lambda x: conocidos.fallo(x[0]))
        threading.Thread(target=cola.oir, args=(entrada,), name="ordenes", daemon=True).start()
        emitir("hay", generos=cola.generos())
        biblioteca = Biblioteca(config.carpeta(cfg, "biblioteca"))
        inicio, hechas, tanda, con_coros = time.monotonic(), 0, 0, {f["id"] for f in biblioteca.lista()}

        def coros(todas_ellas: bool):
            """Cada tanda: las primeras ya suenan con sus coros bien puestos, sin esperar al final."""
            nonlocal tanda, con_coros
            tanda = 0
            van = cola.dadas if todas_ellas else hechas
            emitir("progreso", n=van, total=len(cola), hechas=van, cancion="", etapa="coros", faltan_s=None)
            memoria.esperar()
            fichas = biblioteca.todas()
            estructura.completar(cfg, [f for f in fichas if todas_ellas or f["id"] not in con_coros])
            con_coros = {f["id"] for f in fichas}
            return fichas

        def paso(n, total, ruta, etapa):
            nonlocal hechas, tanda
            if etapa == "ritmo":
                if tanda >= cfg["app"]["tanda"]:
                    coros(False)
                memoria.esperar()
            hechas, tanda = (n, tanda + 1) if etapa == "lista" else (hechas, tanda)
            resta = (time.monotonic() - inicio) / hechas * (total - hechas) if hechas else None
            emitir("progreso", n=n, total=total, hechas=hechas, cancion=Path(ruta).stem, etapa=etapa, faltan_s=resta)

        r = analizar(cfg, archivos=cola, completa=True, paso=paso) if faltan else {"errores": []}
        nuevas, malas = cola.dadas - len(r["errores"]), {ruta for ruta, _ in r["errores"]}
        try:
            conocidos.anotar([x[0] for x in cola.salieron], [x[0] for x in cola.salieron if x[1] in malas])
        except OSError as x:
            print(f"No se pudo recordar cuáles fallaron: {x}")
        if nuevas:
            fichas = coros(True)
            memoria.esperar()
            palabras.completar(cfg, fichas)
        emitir("fin", motivo="listo", nuevas=nuevas, ya=len(listas), faltan=cola.total - cola.dadas, errores=[{"cancion": Path(a).stem, "texto": t} for a, t in r["errores"]])
    except Exception as x:
        import traceback

        traceback.print_exc()
        emitir("fin", motivo="error", texto=f"{type(x).__name__}: {x}", errores=[])
    emitir.vaciar(5)
    os._exit(0)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--padre", type=int)
    p.add_argument("--primero", default="", help="género que se prepara antes que los demás")
    p.add_argument("--cuantas", type=int, default=0, help="se detiene después de estas; 0 es todas")
    a = p.parse_args()
    correr(a.padre, a.primero, a.cuantas)
