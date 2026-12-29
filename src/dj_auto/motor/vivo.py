"""DJ en vivo: un hilo toca, otro calcula la transición siguiente y la consola recibe pedidos.

La canción que suena siempre está completa en la `Linea`. Una transición es un plan que se puede cambiar hasta que empieza.
Si el cálculo se atrasa, la canción sigue; si está por acabarse, vuelve unos compases atrás, a tiempo y sin corte.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path

import numpy as np

from dj_auto.config import carpeta, elegir_perfil, limitar_equipo
from dj_auto.ficha import genero
from dj_auto.motor import aprender, estilos, guardadas, ondas, parejas
from dj_auto.motor.dj import DJ, Paso, Pedido, en_fase, salto_tempo
from dj_auto.motor.estirar import FS
from dj_auto.motor.salida import AJUSTES as DE_SALIDA
from dj_auto.motor.salida import Aparte

# Valores por defecto. Se cambian en config.yaml, dentro de dj: vivo:
AJUSTES = DE_SALIDA | {
    "margen_s": 15,         # tiempo mínimo que se reserva para calcular antes de la primera salida posible
    "margen_max_s": 60,     # si el cálculo no llega, el margen se duplica hasta aquí
    "seguridad_s": 2,       # un plan no se cambia ni se agrega si empieza antes de esto
    "apuro_s": 6,           # con una mezcla válida que empieza en menos que esto, se deja de buscar; sube si cada intento tarda más
    "reintento_s": 20,      # espera para volver a buscar si no hubo ninguna salida válida
    "vuelta_s": 90,         # cuánto retrocede la canción si se acaba sin transición lista
    "bajada_s": 12,         # el volumen baja poco a poco desde antes de un trozo que pasaría el tope
    "subida_db_s": 0.1,     # y se recupera así de lento
    "salida_suave_s": 6,
    "bloque": 2048,
    "proximas": 6,          # canciones de la ruta que se muestran
    "por_guardar": 4,       # últimos cambios cuyo sonido se conserva por si la persona quiere guardarlos; cada uno ocupa unos 20 MB
}
_CRUCE = int(0.012 * FS)


@dataclass(eq=False)
class PedidoVivo(Pedido):
    """`texto` puede ser un identificador; `nombre` es lo que lee la gente."""

    nombre: str = ""
    n: int = field(default_factory=count(1).__next__)
    intentos: int = 0       # canciones con las que no se dejó mezclar
    igual: bool = False     # la persona la quiere aunque no combine
    fallo: str = ""         # última canción con la que se buscó sin suerte
    avisado: bool = False   # ya se advirtió que esos géneros casi nunca gustan juntos

    def __post_init__(self):
        self.nombre = self.nombre or self.texto


@dataclass(eq=False)
class Tramo:
    """Una canción completa a su volumen en la sesión, con un retroceso listo por si no llega la transición."""

    audio: np.ndarray
    tope: float             # volumen general máximo para que no pase el pico
    sale: int               # si no hay plan, aquí vuelve atrás
    entra: int              # y aquí sigue
    puente: np.ndarray      # cruce corto entre los dos puntos
    cancion: object = None
    g: float = 1.0          # volumen con el que está en la sesión


@dataclass(eq=False)
class Plan:
    """Una transición lista para sonar. Se puede reemplazar hasta que empieza."""

    paso: Paso
    trozo: np.ndarray
    tope: float
    destino: Tramo
    sigue: int              # muestra de la canción nueva después del trozo
    g: float
    atendido: Pedido | None = None
    fichas: list | None = None   # si el pedido cambió el género
    de: object = None       # la canción que sale
    inicio: int = 0         # muestra de la sesión en que empezó de verdad
    tras_vuelta: bool = False   # llegó tarde: suena cuando la canción vuelva atrás y pase otra vez por su punto


def _tope(x: np.ndarray, pico_maximo: float) -> float:
    return min(1.0, pico_maximo / max(1e-9, float(x.max()), -float(x.min())))


def preparar_tramo(a, g: float, pico_maximo: float, desde: int = 0, vuelta_s: float = AJUSTES["vuelta_s"]) -> Tramo:
    x = (a.capas.sum(0) * np.float32(g)).astype(np.float32)
    n = len(x)
    # El retroceso va antes de que la canción se apague
    s = np.sqrt((x[: n // FS * FS].reshape(-1, FS, 2) ** 2).mean((1, 2)))
    final = (int(np.flatnonzero(s > 0.4 * np.median(s))[-1]) + 1) * FS
    beats = np.round(np.asarray(a.huella["tiempos"]) * FS).astype(int)
    unos = beats[np.flatnonzero(a.huella["unos"])]
    unos = unos[(unos >= 0) & (unos < n - FS)]
    antes = unos[unos <= final]
    if len(antes) and antes[-1] >= desde + 10 * FS:
        unos = antes
    if len(unos) > 1:
        compas = float(np.median(np.diff(unos)))
        atras = 8 * int(np.ceil(vuelta_s * FS / compas / 8))   # frases completas de 8 compases
        sale, entra = int(unos[-1]), int(unos[max(0, len(unos) - 1 - atras)])
        m, k = int(0.006 * FS), int(0.05 * FS)
        if entra >= m:
            entra += en_fase(x[sale: sale + k].mean(1), x[entra - m: entra + k + m].mean(1)) - m
    else:
        sale, entra = n - _CRUCE, 0
    sube = np.linspace(0, 1, _CRUCE, dtype=np.float32)[:, None]
    puente = x[sale: sale + _CRUCE] * (1 - sube) + x[entra: entra + _CRUCE] * sube
    return Tramo(x, _tope(x, pico_maximo), sale, entra + _CRUCE, puente, a, float(g))


class Linea:
    """Lo que va a sonar. `leer` nunca espera al cálculo: siempre hay canción."""

    def __init__(self, tramo: Tramo, ajustes: dict):
        self.ajustes, self.candado = ajustes, threading.Lock()
        self.tramo, self.pos = tramo, 0
        self.cruce: tuple[np.ndarray, float] | None = None   # transición o retroceso que suena ahora
        self.en_cruce = 0
        self.plan: Plan | None = None
        self.empezado: Plan | None = None
        self.entregado, self.volumen = 0, tramo.tope
        self.vueltas = 0
        self.apagar: tuple[int, int] | None = None   # muestra en que empieza la salida suave y su largo
        self.sonando: Plan | None = None   # la última transición que empezó
        self.fotos: deque = deque(maxlen=400)   # qué se entregó en cada bloque: lo que se oye va unos segundos atrás

    def donde(self) -> tuple[Tramo, int, int, int]:
        """Canción, muestra desde la que se puede cambiar, su muestra en la sesión y cuánto falta para llegar."""
        with self.candado:
            falta = len(self.cruce[0]) - self.en_cruce if self.cruce else 0
            return self.tramo, self.pos, self.entregado + falta, falta

    def falta_plan(self) -> float:
        """Segundos para que empiece la transición preparada."""
        with self.candado:
            if not self.plan:
                return float("inf")
            origen, t = self.plan.paso.origen, self.tramo
            falta = origen - self.pos if not self.plan.tras_vuelta else max(0, t.sale - self.pos) + len(t.puente) + origen - t.entra
            return (falta + (len(self.cruce[0]) - self.en_cruce if self.cruce else 0)) / FS

    def oyendo(self, muestra: int) -> tuple[Tramo, int, Plan | None]:
        """Canción, posición en ella y última transición que había empezado en esa muestra de la sesión."""
        with self.candado:
            fotos = list(self.fotos) or [(0, self.tramo, 0, None)]
        en, tramo, pos, plan = next((f for f in reversed(fotos) if f[0] <= muestra), fotos[0])
        return tramo, pos + max(0, muestra - en), plan

    def cancelar(self, plan: Plan) -> bool:
        """Falso si ya empezó, está por empezar o fue reemplazado."""
        with self.candado:
            if self.plan is not plan or not plan.tras_vuelta and plan.paso.origen - self.pos < self.ajustes["seguridad_s"] * FS:
                return False
            self.plan = None
            return True

    def vuelve_a(self, origen: int) -> bool:
        """Si la canción vuelve atrás, ¿pasará otra vez por ese punto?"""
        t = self.tramo
        return t.entra + self.ajustes["seguridad_s"] * FS <= origen <= t.sale

    def programar(self, tramo: Tramo, plan: Plan, esperar_vuelta: bool = False) -> bool:
        """Falso si ya es tarde: la canción pasó ese punto o ya empezó otra transición.

        Con `esperar_vuelta`, una transición que llegó tarde se guarda para cuando la canción vuelva atrás.
        """
        with self.candado:
            falta = len(self.cruce[0]) - self.en_cruce if self.cruce else 0
            tarde = plan.paso.origen < self.pos or plan.paso.origen - self.pos + falta < self.ajustes["seguridad_s"] * FS
            if self.apagar or self.tramo is not tramo:
                return False
            if tarde:
                if not esperar_vuelta or not self.vuelve_a(plan.paso.origen):
                    return False
                plan.tras_vuelta = True
            self.plan = plan
            return True

    def tomar_empezado(self) -> Plan | None:
        with self.candado:
            p, self.empezado = self.empezado, None
            return p

    def terminar(self, segundos: float) -> None:
        with self.candado:
            self.apagar = self.apagar or (self.entregado, max(1, int(segundos * FS)))

    def _curva(self, n: int, tope: float, falta: int, proximo: float) -> np.ndarray:
        """Volumen general para `n` muestras: una recta que llega a `proximo` justo cuando empieza lo siguiente."""
        v0 = v1 = self.volumen
        if proximo < v0 and falta <= self.ajustes["bajada_s"] * FS:
            v1 = v0 - (v0 - proximo) * n / falta
        elif v0 < tope:
            v1 = min(tope, v0 * 10 ** (self.ajustes["subida_db_s"] * n / FS / 20))
        self.volumen = v1
        return np.linspace(v0, v1, n, endpoint=False, dtype=np.float32)[:, None]

    def leer(self, n: int) -> np.ndarray | None:
        """Las próximas `n` muestras, o None cuando terminó la salida suave."""
        with self.candado:
            if self.apagar and self.entregado >= sum(self.apagar):
                return None
            salida, hecho = np.empty((n, 2), np.float32), 0
            self.fotos.append((self.entregado, self.tramo, self.pos, self.sonando))
            while hecho < n:
                t, p = self.tramo, self.plan if self.plan and not self.plan.tras_vuelta else None
                if self.cruce:
                    x, tope = self.cruce
                    falta = len(x) - self.en_cruce
                    k = min(n - hecho, falta)
                    salida[hecho: hecho + k] = x[self.en_cruce: self.en_cruce + k] * self._curva(k, tope, falta, t.tope)
                    self.en_cruce += k
                    if k == falta:
                        self.cruce = None
                elif p and self.pos >= p.paso.origen:
                    p.inicio = self.entregado + hecho
                    self.empezado, self.sonando, self.plan = p, p, None
                    self.cruce, self.en_cruce, self.tramo, self.pos = (p.trozo, p.tope), 0, p.destino, p.sigue
                    continue
                elif not p and self.pos >= t.sale:
                    self.cruce, self.en_cruce, self.pos = (t.puente, t.tope), 0, t.entra
                    self.vueltas += 1
                    if self.plan:
                        self.plan.tras_vuelta = False
                    continue
                else:
                    falta = (p.paso.origen if p else t.sale) - self.pos
                    k = min(n - hecho, falta)
                    salida[hecho: hecho + k] = t.audio[self.pos: self.pos + k] * self._curva(k, t.tope, falta, p.tope if p else t.tope)
                    self.pos += k
                hecho += k
            if self.apagar:
                desde, largo = self.apagar
                salida *= np.clip(1 - (self.entregado - desde + np.arange(n, dtype=np.float32)) / largo, 0, 1)[:, None] ** 2
            self.entregado += n
            return salida


class Calificable:
    """Votar y guardar los cambios que ya se oyeron. Quien hereda tiene `cfg`, `sesion`, `pasos`, `por_guardar` y `_sonadas`."""

    def _oido(self, numero: int | None) -> int:
        """El número de un cambio que ya sonó completo; sin número, el último. 0 si todavía no se puede opinar."""
        n, hay = numero or self._sonadas(), self._sonadas()
        if 1 <= n <= hay:
            return n
        self.avisar("  Todavía no ha sonado ninguna transición completa" if numero is None else f"  La transición {n} todavía no termina o no existe")
        self.evento("advertencia", codigo="sin_transicion")
        return 0

    def calificar(self, buena: bool, numero: int | None = None, comentario: str = "", muy: bool = False) -> bool:
        """Vota una transición que ya sonó completa; sin número, la última. La próxima que se calcule ya lo tiene en cuenta."""
        n = self._oido(numero)
        if not n:
            return False
        p = self.pasos[n - 1]
        aprender.votar_en_vivo(self.cfg, self.sesion, n, p, buena, comentario, muy)
        p["voto"] = buena
        self.avisar(f"  Anotado: {p['a']} → {p['b']} fue {'muy ' * (buena and muy)}{'buena' if buena else 'mala'}")
        self.evento("voto", numero=n, buena=buena, muy=buena and muy, a=p["a"], b=p["b"], comentario=comentario)
        return True

    def no_van(self, numero: int | None = None) -> bool:
        """Esas dos canciones no van juntas, con ningún efecto. Si el cambio no tenía voto, cuenta como malo, pero la culpa es de la pareja."""
        n = self._oido(numero)
        if not n:
            return False
        p = self.pasos[n - 1]
        parejas.marcar(self.cfg, p)
        self.ruta_vieja = True                   # lo que venía después pudo contar con esa pareja
        if "voto" not in p:
            self.calificar(False, n)
        self.avisar(f"  Anotado: {p['a']} y {p['b']} no van juntas")
        self.evento("aviso", codigo="no_van", cancion=p["a"], pedido=p["b"])
        return True

    def guardar(self, numero: int | None = None) -> bool:
        """Guarda un cambio reciente tal como sonó, para repetirlo. Sin número, el último que se oyó."""
        n = numero or self._sonadas()
        if n not in self.por_guardar:
            ya = 1 <= n <= len(self.pasos) and "guardada" in self.pasos[n - 1]
            self.avisar("  Esa mezcla ya está guardada" if ya else "  Esa mezcla ya no se puede guardar")
            self.evento("aviso" if ya else "advertencia", codigo="ya_guardada" if ya else "no_guardable")
            return ya
        a, paso, g = self.por_guardar[n]
        x = guardadas.guardar(self.cfg, a, paso, g)
        parejas.quitar(self.cfg, (a.id, paso.b.id))      # manda lo último que dijo
        self.pasos[n - 1]["guardada"] = x["clave"]
        del self.por_guardar[n]
        self.avisar(f"  Guardada: {a.nombre} → {paso.b.nombre}")
        self.evento("aviso", codigo="guardada", cancion=a.nombre, pedido=paso.b.nombre)
        return True


class Vivo(Calificable):
    # La ventana lo cambia por una función que recibe el tipo de suceso y sus datos; la consola usa `avisar`
    evento = staticmethod(lambda tipo, **datos: None)
    cfg = property(lambda self: self.dj.cfg)

    def __init__(self, dj: DJ, salida, avisar=print, evento=None):
        self.dj, self.salida, self.avisar, self.evento = dj, salida, avisar, evento or self.evento
        self.ajustes = AJUSTES | (dj.cfg["dj"].get("vivo") or {})
        self.pico = dj.cfg["motor"]["pico_maximo"]
        self.entrada: queue.Queue = queue.Queue()   # un pedido, None para "siguiente", o (orden, datos...)
        self.pendientes: list[Pedido] = []
        self.fin = threading.Event()
        self.pasos: list[dict] = []
        self.por_guardar: dict[int, tuple] = {}   # número de cambio: la canción que salía, el cambio y su volumen
        self.sesion = time.strftime("vivo-%Y%m%d-%H%M%S")
        self.preguntada = 0              # transición por la que ya se pidió voto
        self.margen = self.ajustes["margen_s"]
        self.saltar = False
        self.no_antes = 0               # muestra de la sesión para reintentar una búsqueda normal
        self.fallidos: list[Pedido] = []   # pedidos que no se dejaron mezclar con la canción actual
        self.tardes = 0                 # veces seguidas que el cálculo llegó tarde
        self.entro_por_pedido = False
        self.buscando_normal = self.cortada = False
        self.intento_s = 0.0            # lo que tarda cada intento de mezcla en este equipo
        self.marca = time.perf_counter()
        self.perdidas = 0               # mezclas de la última búsqueda que ya no alcanzaban a sonar
        self.calculando = False
        self.atendiendo: Pedido | None = None   # el pedido para el que se busca mezcla ahora
        self.ruta: list[dict] = []      # próximas canciones si nadie pide nada
        self.ruta_vieja = True
        self.respaldada: Tramo | None = None   # la canción que el proceso del sonido puede seguir solo
        dj.interrumpir, dj.alcanza = self._interrumpir, self._alcanza

    # Desde la consola o la ventana

    def pedir(self, texto: str, nombre: str = "") -> bool:
        try:
            fichas, _ = self.dj.bib.pedir(texto)
        except ValueError as x:
            self.avisar(f"  No se puede pedir: {x}")
            self.evento("advertencia", codigo="no_existe", pedido=nombre or texto)
            return False
        if any(x.texto == texto for x in self._pedidos()):
            self.avisar(f"  Ya estaba pedido: {nombre or texto}")
            self.evento("aviso", codigo="ya_pedido", pedido=nombre or texto)
            return True
        p = PedidoVivo(round(self.linea.entregado / FS, 1), texto, nombre)
        self.entrada.put(p)
        self.avisar(f"  Pedido anotado: {p.nombre}")
        self.evento("aviso", codigo="pedido", pedido=p.nombre, otro_tempo=self._otro_tempo(fichas))
        return True

    def _otro_tempo(self, fichas: list[dict]) -> bool:
        """¿Ninguna de esas canciones va a una velocidad parecida a la que suena? Entonces la mezcla será más difícil."""
        bpm = float(self.e.a.huella["bpm"])
        r = [abs(np.log2(float(f["bpm"]) / bpm)) for f in fichas]
        return min((min(x, abs(x - 1)) for x in r), default=0.0) > np.log2(1 + self.dj.cfg["reglas"]["tempo_max"])

    def quitar(self, n: int) -> None:
        """Olvida un pedido que todavía no suena."""
        self.entrada.put(("quitar", n))

    def igual(self, n: int) -> None:
        """Ese pedido entra aunque no combine."""
        self.entrada.put(("igual", n))

    def antes(self, n: int, texto: str, nombre: str = "") -> None:
        """Pone otra canción delante de ese pedido, para llegar mejor a él."""
        self.dj.bib.pedir(texto)     # si no existe, que falle aquí y no en el cálculo
        self.entrada.put(("antes", n, PedidoVivo(round(self.linea.entregado / FS, 1), texto, nombre)))

    def ritmo(self, nombre: str) -> None:
        if nombre not in self.dj.cfg["dj"]["ritmos"]:
            raise ValueError(f"Ritmo desconocido: {nombre}")
        self.entrada.put(("ritmo", nombre))

    def biblioteca(self, fichas: list[dict]) -> None:
        """Canciones nuevas ya analizadas: entran en juego sin parar la música."""
        self.entrada.put(("fichas", fichas))

    def _atraso(self) -> float:
        """Segundos entre lo que entrega la línea y lo que se oye."""
        medir = getattr(getattr(self, "salida", None), "atraso", None)
        return medir() if medir else self.ajustes["latencia_s"]

    def _sonadas(self) -> int:
        ahora = self.linea.entregado / FS - self._atraso()
        return sum(p["en_sesion"][2] <= ahora for p in list(self.pasos))

    def _pedir_voto(self) -> None:
        n = self._sonadas()
        if n > self.preguntada:
            self.preguntada = n
            p = self.pasos[n - 1]
            self.avisar(f"  ¿Qué tal el cambio a {p['b']} ({p['tecnica']})? Escribe `buena` o `mala`")

    def estado(self) -> dict:
        """Lo que se oye ahora mismo, para la ventana. No espera al cálculo."""
        ahora = max(0, self.linea.entregado - int(self._atraso() * FS))
        tramo, pos, plan = self.linea.oyendo(ahora)
        cancion, segundo = tramo.cancion, pos / FS
        proxima = mezcla = None
        for p in dict.fromkeys(p for p in (plan, self.linea.sonando) if p):   # la que se oye y la que ya se entregó
            m, en = p.paso.candidata.medidas, ahora - p.inicio
            if en < m["entrada"]:
                cancion, segundo = p.de, (p.paso.origen + en) / FS
            elif en < len(p.trozo):
                cancion, segundo = p.destino.cancion, (p.sigue - len(p.trozo) + en) / FS
            if en < m["inicio"]:
                proxima = self._proxima(p, (m["inicio"] - en) / FS)
                break
            if en < m["fin"]:
                mezcla = {"a": self._datos(p.paso.b), "de": self._datos(p.de), "tecnica": p.paso.candidata.tecnica.nombre,
                          "avance": round((en - m["inicio"]) / max(1, m["fin"] - m["inicio"]), 3)}
        p = self.linea.plan
        if not proxima and p:
            proxima = self._proxima(p, self.linea.falta_plan() + self._atraso() + p.paso.candidata.medidas["inicio"] / FS)
        platos = self._platos(ahora, cancion, segundo, plan, p)
        listo = p.atendido if p else None
        pedidos = [{"n": x.n, "nombre": x.nombre, "intentos": x.intentos, "igual": x.igual,
                    "estado": "listo" if x is listo else "buscando" if x is self.atendiendo else "espera"} for x in self._pedidos()]
        fuera = {cancion.id if cancion else "", (proxima or {}).get("id")}
        n, voto = self._sonadas(), None
        if n and "voto" not in self.pasos[n - 1]:
            q = self.pasos[n - 1]
            voto = {"numero": n, "a": q["a"], "b": q["b"], "tecnica": q["tecnica"]}
        return {"cancion": self._datos(cancion), "posicion": round(max(0.0, segundo), 2),
                "duracion": round(float(cancion.huella["duracion"]), 2) if cancion else 0.0, "proxima": proxima, "mezcla": mezcla, "platos": platos,
                "pedidos": pedidos, "ruta": [x for x in self.ruta if x["id"] not in fuera], "votar": voto, "calculando": self.calculando, "apurado": self.saltar,
                "tocado_s": round(ahora / FS, 1), "transiciones": len(self.pasos)}

    def _platos(self, ahora: int, cancion, segundo: float, plan: Plan | None, viene: Plan | None) -> list[dict]:
        """Por dónde va cada canción que se oye, y por dónde entrará la que sigue."""
        if cancion is None:
            return []
        dura = lambda c: float(c.huella["duracion"])
        r, motor = [], self.dj.cfg["motor"]
        for p in dict.fromkeys(p for p in (plan, self.linea.sonando) if p):
            en, m = ahora - p.inicio, p.paso.candidata.medidas
            if 0 <= en < len(p.trozo):
                r = ondas.platos(self._datos(p.de), self._datos(p.paso.b), *ondas.mapas(p.de, p.paso, motor), en, m["inicio"], m["fin"], dura(p.de), dura(p.paso.b))
                break
            if en < 0:                                  # ya se entregó, pero lo que se oye va atrás
                viene = p
                break
        r = r or [ondas.plato(self._datos(cancion), "suena", segundo, 1.0, dura(cancion))]
        if len(r) == 1 and viene:
            entra = ondas.mapas(viene.de, viene.paso, motor)[1].en(viene.paso.candidata.medidas["inicio"])
            r.append(ondas.plato(self._datos(viene.paso.b), "sigue", entra / FS, 0.0, dura(viene.paso.b)))
        return r

    def _pedidos(self) -> list[PedidoVivo]:
        """Los que faltan, con los recién llegados que el cálculo todavía no recoge."""
        with self.entrada.mutex:
            return [*self.pendientes, *(x for x in self.entrada.queue if isinstance(x, Pedido))]

    def _proxima(self, p: Plan, faltan: float) -> dict:
        return self._datos(p.paso.b) | {"tecnica": p.paso.candidata.tecnica.nombre, "faltan": round(max(0.0, faltan), 1), "pedido": p.atendido is not None}

    @staticmethod
    def _datos(c) -> dict:
        return {"id": c.id, "nombre": c.nombre, "genero": c.genero} if c else {}

    def siguiente(self) -> None:
        # Un cambio ya entregado al sonido puede no oírse todavía: pedir otro cortaría a la que está por entrar
        p, ahora = self.linea.sonando, self.linea.entregado - self._atraso() * FS
        if p and ahora - p.inicio < p.paso.candidata.medidas["inicio"]:
            self.avisar(f"  Ya viene {p.paso.b.nombre}")
            self.evento("aviso", codigo="ya_viene", pedido=p.paso.b.nombre)
            return
        self.entrada.put(None)

    def pausar(self, si: bool) -> None:
        self.salida.pausar(si)

    def volumen(self, v: float) -> None:
        self.salida.volumen(v)

    def salir(self, segundos: float | None = None) -> None:
        segundos = self.ajustes["salida_suave_s"] if segundos is None else segundos
        self.fin.set()
        self.linea.terminar(segundos)
        if hasattr(self.salida, "apagar"):
            self.salida.apagar(segundos)   # baja desde lo que se oye ahora, sin esperar a que se vacíe la reserva

    def empezar(self, inicio: str) -> None:
        self.preparar(inicio)
        self.arrancar()

    def preparar(self, inicio: str) -> None:
        """Lo lento: elige y carga la primera canción."""
        self.e = self.dj.empezar(inicio)
        self.tramo = preparar_tramo(self.e.a, self.e.g, self.pico, 0, self.ajustes["vuelta_s"])
        self.linea = Linea(self.tramo, self.ajustes)
        self.avisar(f"       0 s  {self.e.a.nombre}")

    def arrancar(self) -> None:
        self.toca = threading.Thread(target=self._tocar, name="tocar", daemon=True)
        self.calcula = threading.Thread(target=self._calcular, name="calcular", daemon=True)
        self.toca.start()
        self.calcula.start()

    # Hilo que toca

    def _tocar(self) -> None:
        try:
            while (x := self.linea.leer(self.ajustes["bloque"])) is not None:
                self.salida.escribir(x)
                self._respaldar()
            self.salida.cerrar()
        except Exception as x:
            self.avisar(f"  La salida de audio falló y no se pudo recuperar: {x}")
            self.evento("error", codigo="sin_sonido", texto=str(x))
        finally:
            self.fin.set()

    def _respaldar(self) -> None:
        """Cada vez que cambia la canción, el proceso del sonido se entera de cómo seguir sin este."""
        if self.respaldada is self.linea.tramo or not hasattr(self.salida, "respaldo"):
            return
        t, pos, en, _ = self.linea.donde()
        self.respaldada = t
        if t.cancion is not None and hasattr(t.cancion, "carpeta"):
            self.salida.respaldo(capas=str(t.cancion.carpeta / "capas"), pos=int(pos), en=int(en), g=float(t.g * t.tope), sale=int(t.sale), entra=int(t.entra))

    # Hilo que calcula: es el único que usa el DJ

    def _calcular(self) -> None:
        while not self.fin.is_set():
            try:
                self._turno()
            except Exception as x:   # la música no depende de este hilo
                self.calculando, self.atendiendo = False, None
                self.avisar(f"  Falló el cálculo ({type(x).__name__}: {x}). La música sigue y se intenta otra vez")
                self.evento("advertencia", codigo="calculo", texto=f"{type(x).__name__}: {x}")
                self.fin.wait(2)

    def _interrumpir(self, validas: list[Paso]) -> bool:
        """Lo consulta el DJ entre mezcla y mezcla."""
        ya = time.perf_counter()
        if ya - self.marca > 0.3:   # menos que eso no fue un intento
            self.intento_s = max(ya - self.marca, 0.7 * self.intento_s)
        self.marca = ya
        corta = self.fin.is_set() or self.linea.empezado is not None or self.buscando_normal and not self.entrada.empty()
        if validas and not corta:
            _, pos, _, falta = self.linea.donde()
            queda = min([(v.origen - pos + falta) / FS for v in validas] + [self.linea.falta_plan()])
            corta = queda < self._apuro()
        self.cortada = self.cortada or corta
        return corta

    def _apuro(self) -> float:
        """Segundos que hacen falta para un intento más y para dejarlo listo."""
        return max(self.ajustes["apuro_s"], 1.2 * self.intento_s + self.ajustes["seguridad_s"] + 1)

    def _alcanza(self, origen: int) -> bool:
        _, pos, _, falta = self.linea.donde()
        if origen >= pos and (origen - pos + falta) / FS >= self._apuro():
            return True
        if self.tardes and self.linea.vuelve_a(origen):
            return True   # este equipo va justo de tiempo: vale una que suene en la segunda pasada
        self.perdidas += 1
        return False

    def _llego_tarde(self) -> None:
        self.tardes += 1
        self.margen = min(self.ajustes["margen_max_s"], 2 * self.margen)

    def _confirmar(self) -> None:
        """Si la transición preparada ya empezó, el DJ pasa a la canción nueva."""
        p, e = self.linea.tomar_empezado(), self.e
        if not p:
            return
        e.cursor, e.reloj = p.paso.origen, p.inicio
        bien, sale, volumen = True, e.a, e.g
        try:
            self.pasos.append(self.dj.avanzar(e, p.paso, len(p.trozo), p.g, p.sigue, p.atendido))
        except Exception as x:   # la canción nueva ya suena: el DJ tiene que seguir desde ella
            bien = False
            e.a, e.g, e.cursor, e.reloj = p.paso.b, p.g, p.sigue, p.inicio + len(p.trozo)
            self.avisar(f"  No se guardaron los datos de este cambio ({type(x).__name__}: {x})")
        if bien and "guardada" not in self.pasos[-1] and "rescate" not in self.pasos[-1]:
            self.por_guardar[len(self.pasos)] = sale, p.paso, volumen
            for n in sorted(self.por_guardar)[: -self.ajustes["por_guardar"]]:
                del self.por_guardar[n]
        if p.atendido:
            self.pendientes = [x for x in self.pendientes if x is not p.atendido]
            e.fichas = p.fichas
        self.entro_por_pedido = bien and p.atendido is not None
        self.tramo, self.margen, self.saltar = p.destino, self.ajustes["margen_s"], False
        self.no_antes, self.tardes, self.fallidos, self.ruta_vieja = 0, 0, [], True

    def _recibir(self, espera: float) -> None:
        try:
            x = self.entrada.get(timeout=espera) if espera else self.entrada.get_nowait()
            while True:
                if x is None:
                    self.saltar = True
                elif isinstance(x, tuple):
                    getattr(self, f"_al_{x[0]}")(*x[1:])
                else:
                    self.pendientes.append(x)
                x = self.entrada.get_nowait()
        except queue.Empty:
            pass

    def _al_quitar(self, n: int) -> None:
        plan = self.linea.plan
        for p in [x for x in self.pendientes if x.n == n]:
            if plan and plan.atendido is p and not self.linea.cancelar(plan):
                self.evento("advertencia", codigo="ya_viene", pedido=p.nombre)   # ya no hay tiempo de cambiarlo
                continue
            self.pendientes.remove(p)
            self.fallidos = [x for x in self.fallidos if x is not p]
            if not self.fallidos:
                self.dj.hacia = []     # ya nadie espera: no hace falta acercarse a nada
            self.no_antes = 0

    def _al_igual(self, n: int) -> None:
        for p in [x for x in self.pendientes if x.n == n]:
            p.igual = True
            self.fallidos = [x for x in self.fallidos if x is not p]

    def _al_antes(self, n: int, nuevo: PedidoVivo) -> None:
        if not any(x.texto == nuevo.texto for x in self.pendientes):
            self.pendientes.insert(next((k for k, x in enumerate(self.pendientes) if x.n == n), len(self.pendientes)), nuevo)

    def _al_ritmo(self, nombre: str) -> None:
        self.dj.cfg["dj"]["ritmo"] = nombre
        plan = self.linea.plan
        if plan and not plan.atendido and self.linea.falta_plan() > self.ajustes["margen_max_s"]:
            self.linea.cancelar(plan)   # se decidió con el ritmo anterior y hay tiempo de sobra para otra
        self.no_antes = 0

    def _al_fichas(self, fichas: list[dict]) -> None:
        ids = {f["id"] for f in self.e.fichas}
        self.dj.bib.fichas = fichas
        for grupo in self.dj.bib.generos().values():
            if any(f["id"] in ids for f in grupo):
                self.e.fichas = grupo
                break
        self.no_antes, self.ruta_vieja = 0, True

    def _ver_ruta(self) -> None:
        """Las que seguirían si nadie pide nada. Es solo una idea: cambia con cada pedido."""
        self.ruta_vieja, como = False, getattr(self.dj, "ruta", None)
        if not como:
            return
        plan = self.linea.plan
        try:
            r = como(self.e, self.ajustes["proximas"] + 1)
        except Exception as x:   # es un adorno: no debe estorbar al cálculo
            self.avisar(f"  No se pudo prever la ruta ({type(x).__name__}: {x})")
            r = []
        self.ruta = [x for x in r if not plan or x["id"] != plan.paso.b.id][: self.ajustes["proximas"]]

    def _turno(self) -> None:
        self._confirmar()
        self._pedir_voto()
        self._recibir(0)
        e, plan = self.e, self.linea.plan
        tramo, e.cursor, e.reloj, falta = self.linea.donde()
        if tramo is not self.tramo:   # empezó una transición recién: se confirma en la próxima vuelta
            self.fin.wait(0.02)
            return
        margen = max(0.0, max(self.margen, min(self.ajustes["margen_max_s"], 2 * self._apuro())) - falta / FS)
        beat = 60 / float(e.a.huella["bpm"])
        libre, normal, tope = self.dj.ventana(e, margen)
        pedido = next((p for p in self.pendientes if not any(p is x for x in self.fallidos)), None)
        if plan and plan.atendido:
            pedido = None   # lo que viene ya es un pedido
        if normal[0] + 8 * beat >= tope:   # ya no queda canción para sonar el mínimo
            normal = libre, tope
        cabe = libre + 8 * beat < tope   # si no, se espera a que la canción vuelva atrás
        if cabe and pedido:
            self._para_pedido(pedido, libre, normal, tope)
        elif cabe and self.saltar:
            self._para_saltar(libre, tope)
        elif cabe and not plan and e.reloj >= self.no_antes:
            paso = self._buscar(True, lambda: self.dj.paso_normal(e, normal, tope))
            if paso:
                self._programar(paso)
            elif not self.cortada:
                self.no_antes = self.linea.entregado + int(self.ajustes["reintento_s"] * FS)
                self.avisar(f"  {e.a.nombre}: todavía no hay una salida válida, sigue sonando")
                self.evento("aviso", codigo="sigue", cancion=e.a.nombre)
        else:
            if self.ruta_vieja:
                self._ver_ruta()
            self._recibir(0.1)

    def _buscar(self, normal: bool, como) -> Paso | None:
        self.buscando_normal, self.cortada, self.perdidas, self.marca = normal, False, 0, time.perf_counter()
        self.calculando = True
        try:
            paso = como()
        finally:
            self.calculando = False
        if paso is None and self.perdidas and not self.cortada and self.tardes < 3:
            self._llego_tarde()   # pudo haber una buena que ya pasó: se intenta otra vez con más margen
            self.cortada = True
        return paso

    def _para_pedido(self, pedido: Pedido, libre: float, normal: tuple[float, float], tope: float) -> None:
        e = self.e
        nombre = getattr(pedido, "nombre", pedido.texto)
        fichas, nuevo = self.dj.bib.pedir(pedido.texto)
        if len(fichas) == 1 and fichas[0]["id"] == e.a.id:
            self.avisar(f"  '{nombre}' ya está sonando")
            self.evento("aviso", codigo="ya_suena", pedido=nombre)
            self.pendientes.remove(pedido)
            return
        # Dos pedidos seguidos: el primero suena lo mínimo antes de dar paso al segundo
        en_cola = self.entro_por_pedido and pedido.segundo <= self.pasos[-1]["en_sesion"][1]
        desde = max(libre, normal[0]) if en_cola else libre
        self._advertir(pedido, fichas, desde, tope)
        como = {"igual": True, "probado": pedido.fallo == e.a.id} if getattr(pedido, "igual", False) else {}
        self.atendiendo = pedido
        paso = self._buscar(False, lambda: self.dj.paso_pedido(e, fichas, desde, tope, **como))
        self.atendiendo = None
        if paso and self._programar(paso, pedido, self.dj.bib.generos()[nuevo]):
            return
        if paso is None and not self.cortada or self.tardes >= 3:
            self.fallidos.append(pedido)
            self.tardes, pedido.intentos = 0, getattr(pedido, "intentos", 0) + 1
            self.avisar(f"  ADVERTENCIA: '{nombre}' no se puede mezclar bien con {e.a.nombre}. Queda anotado y se intenta con la siguiente")
            pedido.fallo = e.a.id
            self.evento("advertencia", codigo="no_mezcla", pedido=nombre, n=getattr(pedido, "n", 0), cancion=e.a.nombre, intentos=pedido.intentos, igual=bool(como),
                        **self._recomendada(fichas, desde, tope))

    def _advertir(self, pedido: Pedido, fichas: list[dict], desde: float, tope: float) -> None:
        """La persona dijo que no van juntas, o los votos dicen que esos géneros casi nunca gustan: se avisa antes, y se sigue buscando porque lo pidieron."""
        sale, entra = getattr(self.e.a, "genero", ""), genero(fichas[0]) if "ruta" in fichas[0] else ""
        if getattr(pedido, "avisado", True) or pedido.igual:
            return
        if len(fichas) == 1 and parejas.no_van(self.dj.cfg, self.e.a.id, fichas[0]["id"]):
            pedido.avisado = True
            self.avisar(f"  ADVERTENCIA: dijiste que {self.e.a.nombre} no va con {pedido.nombre}")
            self.evento("advertencia", codigo="no_van", pedido=pedido.nombre, n=pedido.n, cancion=self.e.a.nombre, **self._recomendada(fichas, desde, tope))
            return
        de = float(self.e.a.huella["bpm"])
        a = min((float(f.get("bpm") or 0) for f in fichas), key=lambda x: salto_tempo(de, x))      # de un género se elegiría la más cercana
        if salto_tempo(de, a) > self.dj.cfg["dj"].get("tempo_comodo", (0.04, 0.16))[1]:
            pedido.avisado = True
            self.avisar(f"  ADVERTENCIA: {pedido.nombre} va a {a:.0f} BPM y lo que suena a {de:.0f}. El cambio se va a notar")
            self.evento("advertencia", codigo="tempo_lejos", pedido=pedido.nombre, n=pedido.n, cancion=self.e.a.nombre, de=round(de), a=round(a), **self._recomendada(fichas, desde, tope))
            return
        votos = estilos.choca(self.dj.cfg, sale, entra)
        if votos:
            pedido.avisado = True
            self.avisar(f"  ADVERTENCIA: {sale} con {entra} gustó {votos[0]} de {votos[1]} veces. Puede sonar mal")
            self.evento("advertencia", codigo="no_combina", pedido=pedido.nombre, n=pedido.n, cancion=self.e.a.nombre, sale=sale, entra=entra, buenas=votos[0], total=votos[1],
                        **self._recomendada(fichas, desde, tope))

    def _recomendada(self, fichas: list[dict], desde: float, tope: float) -> dict:
        """Otra canción que ayudaría a llegar a lo pedido, si la hay."""
        try:
            f = self.dj.recomendar(self.e, fichas, desde, tope)
        except Exception as x:   # es una ayuda: no debe estorbar al pedido
            self.avisar(f"  No se pudo recomendar otra ({type(x).__name__}: {x})")
            f = None
        return {"recomendada": Path(f.get("ruta", f["id"])).stem, "recomendada_id": f["id"]} if f else {}

    def _para_saltar(self, libre: float, tope: float) -> None:
        e, plan = self.e, self.linea.plan
        atendido, fichas, hacia = plan.atendido if plan else None, e.fichas, getattr(self.dj, "hacia", [])
        if plan and not plan.tras_vuelta:   # solo sirve una que salga al menos un compás antes que la preparada
            tope = min(tope, plan.paso.origen / FS + (self.dj.cfg["motor"]["antes_beats"] - 4) * 60 / float(e.a.huella["bpm"]))
            if tope <= libre:
                self.saltar = False
                self.evento("aviso", codigo="ya_viene", pedido=getattr(atendido, "nombre", plan.paso.b.nombre))
                return
        if atendido:   # se adelanta el pedido, no se cambia por otra canción
            fichas = self.dj.bib.pedir(atendido.texto)[0]
        paso = self._buscar(False, lambda: self.dj.paso_pedido(e, fichas, libre, tope))
        if paso is None:
            self.dj.hacia = hacia   # nadie se quedó sin su pedido: no hace falta buscarle un puente
        if paso and plan and not plan.tras_vuelta and paso.origen >= plan.paso.origen:
            self.saltar = False   # la que ya estaba lista llega antes
        elif paso and self._programar(paso, atendido, plan.fichas if atendido else None):
            self.saltar = False
        elif paso is None and not self.cortada or self.tardes >= 3:
            self.saltar, self.tardes = False, 0
            self.avisar("  No hay un cambio válido más pronto")
            self.evento("aviso", codigo="sin_salto", cancion=e.a.nombre)

    def _programar(self, paso: Paso, atendido: Pedido | None = None, fichas: list | None = None) -> bool:
        trozo, g, sigue = self.dj.coser(self.e, paso)
        trozo, g = trozo.astype(np.float32, copy=False), float(g)
        destino = preparar_tramo(paso.b, g, self.pico, sigue, self.ajustes["vuelta_s"])
        if not self.linea.programar(self.tramo, Plan(paso, trozo, _tope(trozo, self.pico), destino, sigue, g, atendido, fichas, self.e.a), self.tardes > 0):
            self._llego_tarde()
            return False
        self.margen, self.tardes, self.ruta_vieja = self.ajustes["margen_s"], 0, True
        if paso.candidata.medidas.get("rescate"):
            self.evento("aviso", codigo="rescate", cancion=self.e.a.nombre, pedido=paso.b.nombre)
        self.avisar(f"  Lista: {paso.b.nombre} ({paso.candidata.tecnica.nombre}) en {max(0.0, self.linea.falta_plan()):.0f} s")
        return True


def iniciar(cfg: dict, inicio: str, perfil_pedido=None, semilla: int = 1, avisar=print) -> None:
    """Toca por los parlantes y atiende la consola hasta que se escriba `salir`."""
    from dj_auto.analisis.beats import DetectorBeats

    perfil = elegir_perfil(cfg, perfil_pedido)
    limitar_equipo(perfil)
    dj = DJ(cfg, perfil, DetectorBeats(perfil, carpeta(cfg, "modelos"), cfg["beats"]), semilla, avisar)
    dj.bib.pedir(inicio)   # avisa antes de abrir el audio si no existe
    salida = Aparte(AJUSTES | {k: v for k, v in cfg.get("app", {}).items() if k in DE_SALIDA} | (cfg["dj"].get("vivo") or {}))
    vivo = Vivo(dj, salida, avisar)
    avisar("Preparando la primera canción...")
    vivo.empezar(inicio)
    avisar("Escribe un género o canción y Enter para pedir. `siguiente` cambia pronto. `muy buena`, `buena` o `mala` califica el último cambio, `no van` evita juntar otra vez esas dos canciones y `guardar` lo repite otras veces. `salir` termina.")
    consola = threading.Thread(target=atender, args=(vivo, sys.stdin), daemon=True)
    consola.start()
    while vivo.toca.is_alive():
        try:
            vivo.toca.join(0.5)
        except KeyboardInterrupt:
            vivo.salir()
    vivo.calcula.join(30)
    if salida.cortes:
        avisar(f"  La tarjeta de sonido se quedó sin datos {salida.cortes} veces")
    if consola.is_alive() or vivo.calcula.is_alive():
        sys.stdout.flush()
        os._exit(0)   # la consola sigue esperando una tecla y no deja cerrar con normalidad


def atender(vivo: Vivo, lineas) -> None:
    """Lee órdenes, una por línea, hasta `salir` o hasta que se cierre la entrada."""
    for texto in lineas:
        texto = texto.strip()
        if texto.lower() == "salir":
            break
        if texto.lower() in ("muy buena", "buena", "mala"):
            vivo.calificar(texto.lower() != "mala", muy=texto.lower() == "muy buena")
        elif texto.lower() == "guardar":
            vivo.guardar()
        elif texto.lower() == "no van":
            vivo.no_van()
        elif texto.lower() == "siguiente":
            vivo.siguiente()
        elif texto.lower() == "igual":     # el último que no combinó
            for p in vivo.fallidos[-1:]:
                vivo.igual(p.n)
        elif texto:
            vivo.pedir(texto)
    vivo.salir()
