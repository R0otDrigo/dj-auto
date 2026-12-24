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
from dataclasses import dataclass

import numpy as np

from dj_auto.config import carpeta, elegir_perfil, limitar_equipo
from dj_auto.motor import aprender
from dj_auto.motor.dj import DJ, Paso, Pedido, en_fase
from dj_auto.motor.estirar import FS

# Valores por defecto. Se cambian en config.yaml, dentro de dj: vivo:
AJUSTES = {
    "margen_s": 15,         # tiempo mínimo que se reserva para calcular antes de la primera salida posible
    "margen_max_s": 60,     # si el cálculo no llega, el margen se duplica hasta aquí
    "seguridad_s": 2,       # un plan no se cambia ni se agrega si empieza antes de esto
    "apuro_s": 6,           # con una mezcla válida que empieza en menos que esto, se deja de buscar; sube si cada intento tarda más
    "reintento_s": 20,      # espera para volver a buscar si no hubo ninguna salida válida
    "vuelta_s": 90,         # cuánto retrocede la canción si se acaba sin transición lista
    "bajada_s": 12,         # el volumen baja poco a poco desde antes de un trozo que pasaría el tope
    "subida_db_s": 0.1,     # y se recupera así de lento
    "salida_suave_s": 6,
    "latencia_s": 2.0,      # reserva de sonido en la tarjeta
    "bloque": 2048,
    "salida": None,         # número o nombre del aparato; vacío es el de Windows
}
_CRUCE = int(0.012 * FS)


@dataclass(eq=False)
class Tramo:
    """Una canción completa a su volumen en la sesión, con un retroceso listo por si no llega la transición."""

    audio: np.ndarray
    tope: float             # volumen general máximo para que no pase el pico
    sale: int               # si no hay plan, aquí vuelve atrás
    entra: int              # y aquí sigue
    puente: np.ndarray      # cruce corto entre los dos puntos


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
    return Tramo(x, _tope(x, pico_maximo), sale, entra + _CRUCE, puente)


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
                    self.empezado, self.plan = p, None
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


class Parlantes:
    """Salida real con sounddevice."""

    def __init__(self, ajustes: dict):
        import sounddevice

        self.sd, self.ajustes, self.cortes = sounddevice, ajustes, 0
        self._abrir()

    def _abrir(self) -> None:
        self.s = self.sd.OutputStream(samplerate=FS, channels=2, dtype="float32", device=self.ajustes["salida"],
                                      latency=self.ajustes["latencia_s"])
        self.s.start()

    def escribir(self, x: np.ndarray) -> None:
        for intento in range(6):
            try:
                self.cortes += bool(self.s.write(x))
                return
            except self.sd.PortAudioError:   # por ejemplo, se desconectaron los audífonos
                if intento == 5:
                    raise
                time.sleep(1)
                try:
                    self.s.close(ignore_errors=True)
                    self.sd._terminate()     # sin esto no se ven los aparatos nuevos
                    self.sd._initialize()
                    self._abrir()
                except self.sd.PortAudioError:
                    pass

    def cerrar(self) -> None:
        self.s.stop()    # espera a que suene lo que queda
        self.s.close()


class Vivo:
    def __init__(self, dj: DJ, salida, avisar=print):
        self.dj, self.salida, self.avisar = dj, salida, avisar
        self.ajustes = AJUSTES | (dj.cfg["dj"].get("vivo") or {})
        self.pico = dj.cfg["motor"]["pico_maximo"]
        self.entrada: queue.Queue[Pedido | None] = queue.Queue()   # None es "siguiente"
        self.pendientes: list[Pedido] = []
        self.fin = threading.Event()
        self.pasos: list[dict] = []
        self.sesion = time.strftime("vivo-%Y%m%d-%H%M%S")
        self.preguntada = 0              # transición por la que ya se pidió voto
        self.margen = self.ajustes["margen_s"]
        self.saltar = False
        self.no_antes = 0               # muestra de la sesión para reintentar una búsqueda normal
        self.fallidos: set[int] = set()   # pedidos que no se dejaron mezclar con la canción actual
        self.tardes = 0                 # veces seguidas que el cálculo llegó tarde
        self.entro_por_pedido = False
        self.buscando_normal = self.cortada = False
        self.intento_s = 0.0            # lo que tarda cada intento de mezcla en este equipo
        self.marca = time.perf_counter()
        self.perdidas = 0               # mezclas de la última búsqueda que ya no alcanzaban a sonar
        dj.interrumpir, dj.alcanza = self._interrumpir, self._alcanza

    # Desde la consola

    def pedir(self, texto: str) -> bool:
        try:
            self.dj.bib.pedir(texto)
        except ValueError as x:
            self.avisar(f"  No se puede pedir: {x}")
            return False
        self.entrada.put(Pedido(round(self.linea.entregado / FS, 1), texto))
        self.avisar(f"  Pedido anotado: {texto}")
        return True

    def calificar(self, buena: bool) -> bool:
        """Vota la última transición que ya sonó completa. La próxima que se calcule ya lo tiene en cuenta."""
        n = self._sonadas()
        if not n:
            self.avisar("  Todavía no ha sonado ninguna transición completa")
            return False
        p = self.pasos[n - 1]
        aprender.votar_en_vivo(self.dj.cfg, self.sesion, n, p, buena)
        self.avisar(f"  Anotado: {p['a']} → {p['b']} fue {'buena' if buena else 'mala'}")
        return True

    def _sonadas(self) -> int:
        ahora = (self.linea.entregado / FS) - self.ajustes["latencia_s"]
        return sum(p["en_sesion"][2] <= ahora for p in list(self.pasos))

    def _pedir_voto(self) -> None:
        n = self._sonadas()
        if n > self.preguntada:
            self.preguntada = n
            p = self.pasos[n - 1]
            self.avisar(f"  ¿Qué tal el cambio a {p['b']} ({p['tecnica']})? Escribe `buena` o `mala`")

    def siguiente(self) -> None:
        self.entrada.put(None)

    def salir(self) -> None:
        self.fin.set()
        self.linea.terminar(self.ajustes["salida_suave_s"])

    def empezar(self, inicio: str) -> None:
        self.e = self.dj.empezar(inicio)
        self.tramo = preparar_tramo(self.e.a, self.e.g, self.pico, 0, self.ajustes["vuelta_s"])
        self.linea = Linea(self.tramo, self.ajustes)
        self.avisar(f"       0 s  {self.e.a.nombre}")
        self.toca = threading.Thread(target=self._tocar, name="tocar", daemon=True)
        self.calcula = threading.Thread(target=self._calcular, name="calcular", daemon=True)
        self.toca.start()
        self.calcula.start()

    # Hilo que toca

    def _tocar(self) -> None:
        try:
            while (x := self.linea.leer(self.ajustes["bloque"])) is not None:
                self.salida.escribir(x)
            self.salida.cerrar()
        except Exception as x:
            self.avisar(f"  La salida de audio falló y no se pudo recuperar: {x}")
        finally:
            self.fin.set()

    # Hilo que calcula: es el único que usa el DJ

    def _calcular(self) -> None:
        while not self.fin.is_set():
            try:
                self._turno()
            except Exception as x:   # la música no depende de este hilo
                self.avisar(f"  Falló el cálculo ({type(x).__name__}: {x}). La música sigue y se intenta otra vez")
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
        self.pasos.append(self.dj.avanzar(e, p.paso, len(p.trozo), p.g, p.sigue, p.atendido))
        if p.atendido:
            self.pendientes = [x for x in self.pendientes if x is not p.atendido]
            e.fichas = p.fichas
        self.entro_por_pedido = p.atendido is not None
        self.tramo, self.margen, self.saltar = p.destino, self.ajustes["margen_s"], False
        self.no_antes, self.tardes, self.fallidos = 0, 0, set()

    def _recibir(self, espera: float) -> None:
        try:
            x = self.entrada.get(timeout=espera) if espera else self.entrada.get_nowait()
            while True:
                if x is None:
                    self.saltar = True
                else:
                    self.pendientes.append(x)
                x = self.entrada.get_nowait()
        except queue.Empty:
            pass

    def _turno(self) -> None:
        self._confirmar()
        self._pedir_voto()
        self._recibir(0)
        e, plan = self.e, self.linea.plan
        tramo, e.cursor, e.reloj, falta = self.linea.donde()
        if tramo is not self.tramo:   # empezó una transición recién: se confirma en la próxima vuelta
            return
        margen = max(0.0, max(self.margen, min(self.ajustes["margen_max_s"], 2 * self._apuro())) - falta / FS)
        beat = 60 / float(e.a.huella["bpm"])
        libre, normal, tope = self.dj.ventana(e, margen)
        pedido = next((p for p in self.pendientes if id(p) not in self.fallidos), None)
        if plan and plan.atendido:
            pedido, self.saltar = None, False   # lo que viene ya es un pedido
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
        else:
            self._recibir(0.1)

    def _buscar(self, normal: bool, como) -> Paso | None:
        self.buscando_normal, self.cortada, self.perdidas, self.marca = normal, False, 0, time.perf_counter()
        paso = como()
        if paso is None and self.perdidas and not self.cortada and self.tardes < 3:
            self._llego_tarde()   # pudo haber una buena que ya pasó: se intenta otra vez con más margen
            self.cortada = True
        return paso

    def _para_pedido(self, pedido: Pedido, libre: float, normal: tuple[float, float], tope: float) -> None:
        e = self.e
        fichas, nuevo = self.dj.bib.pedir(pedido.texto)
        if len(fichas) == 1 and fichas[0]["id"] == e.a.id:
            self.avisar(f"  '{pedido.texto}' ya está sonando")
            self.pendientes.remove(pedido)
            return
        # Dos pedidos seguidos: el primero suena lo mínimo antes de dar paso al segundo
        en_cola = self.entro_por_pedido and pedido.segundo <= self.pasos[-1]["en_sesion"][1]
        paso = self._buscar(False, lambda: self.dj.paso_pedido(e, fichas, max(libre, normal[0]) if en_cola else libre, tope))
        if paso and self._programar(paso, pedido, self.dj.bib.generos()[nuevo]):
            return
        if paso is None and not self.cortada or self.tardes >= 3:
            self.fallidos.add(id(pedido))
            self.tardes = 0
            self.avisar(f"  ADVERTENCIA: '{pedido.texto}' no se puede mezclar bien con {e.a.nombre}. Queda anotado y se intenta con la siguiente")

    def _para_saltar(self, libre: float, tope: float) -> None:
        e, plan = self.e, self.linea.plan
        paso = self._buscar(False, lambda: self.dj.paso_pedido(e, e.fichas, libre, tope))
        if paso and plan and not plan.tras_vuelta and paso.origen >= plan.paso.origen:
            self.saltar = False   # la que ya estaba lista llega antes
        elif paso and self._programar(paso):
            self.saltar = False
        elif paso is None and not self.cortada or self.tardes >= 3:
            self.saltar, self.tardes = False, 0
            self.avisar("  No hay un cambio válido más pronto")

    def _programar(self, paso: Paso, atendido: Pedido | None = None, fichas: list | None = None) -> bool:
        trozo, g, sigue = self.dj.coser(self.e, paso)
        trozo, g = trozo.astype(np.float32, copy=False), float(g)
        destino = preparar_tramo(paso.b, g, self.pico, sigue, self.ajustes["vuelta_s"])
        if not self.linea.programar(self.tramo, Plan(paso, trozo, _tope(trozo, self.pico), destino, sigue, g, atendido, fichas), self.tardes > 0):
            self._llego_tarde()
            return False
        self.margen, self.tardes = self.ajustes["margen_s"], 0
        self.avisar(f"  Lista: {paso.b.nombre} ({paso.candidata.tecnica.nombre}) en {max(0.0, self.linea.falta_plan()):.0f} s")
        return True


def iniciar(cfg: dict, inicio: str, perfil_pedido=None, semilla: int = 1, avisar=print) -> None:
    """Toca por los parlantes y atiende la consola hasta que se escriba `salir`."""
    from dj_auto.analisis.beats import DetectorBeats

    perfil = elegir_perfil(cfg, perfil_pedido)
    limitar_equipo(perfil)
    dj = DJ(cfg, perfil, DetectorBeats(perfil, carpeta(cfg, "modelos"), cfg["beats"]), semilla, avisar)
    dj.bib.pedir(inicio)   # avisa antes de abrir el audio si no existe
    salida = Parlantes(AJUSTES | (cfg["dj"].get("vivo") or {}))
    vivo = Vivo(dj, salida, avisar)
    avisar("Preparando la primera canción...")
    vivo.empezar(inicio)
    avisar("Escribe un género o canción y Enter para pedir. `siguiente` cambia pronto. `buena` o `mala` califica el último cambio. `salir` termina.")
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
        if texto.lower() in ("buena", "mala"):
            vivo.calificar(texto.lower() == "buena")
        elif texto.lower() == "siguiente":
            vivo.siguiente()
        elif texto:
            vivo.pedir(texto)
    vivo.salir()
