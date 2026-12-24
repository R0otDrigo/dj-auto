"""Salida de sonido. Quien toca entrega adelantado; el aparato saca trozos cortos con el volumen y la pausa del momento.

La reserva protege de un cálculo lento. El volumen y la pausa se aplican al sacar: responden rápido y siempre en rampa.
El sonido corre en su propio proceso (`Aparte`): algunos cálculos congelan a todo el motor por segundos, y el aparato no espera.
"""

from __future__ import annotations

import json
import math
import os
import struct
import subprocess
import sys
import threading
import time
from collections import deque

import numpy as np

FS = 44100
AJUSTES = {
    "salida": None,         # nombre o número del aparato; vacío es el de Windows
    "latencia_s": 2.0,      # sonido ya listo que se guarda por si el cálculo se atrasa
    "respuesta_s": 0.4,     # lo que tarda en oírse un cambio de volumen o una pausa; con menos, más riesgo de cortes
    "rampa_s": 0.08,        # tiempo para ir de silencio a volumen completo
    "sin_aparato_s": 1.5,   # si el aparato no pide sonido en este tiempo, se vuelve a abrir
}


class Salida:
    """La reserva. Quien hereda llama a `sacar` cada vez que el aparato necesita sonido."""

    def __init__(self, ajustes: dict | None = None):
        self.ajustes = AJUSTES | (ajustes or {})
        self.cupo = int(self.ajustes["latencia_s"] * FS)
        self.cola: deque[np.ndarray] = deque()
        self.hay = self.usado = 0          # muestras en reserva, y cuántas del primer bloque ya salieron
        self.turno = threading.Condition()
        self.nivel = self.meta = 1.0
        self.paso = 1 / (self.ajustes["rampa_s"] * FS)
        self.pausada = self.tapada = self.soltada = self.empezo = self.fin = False
        self.pedidos = self.cortes = 0

    # Quien toca

    def escribir(self, x: np.ndarray) -> None:
        """Espera si la reserva está llena. Si el aparato dejó de pedir, intenta recuperarlo."""
        while True:
            with self.turno:
                if self.soltada:
                    return
                if self.hay < self.cupo:
                    self.cola.append(x)
                    self.hay += len(x)
                    self.empezo = True
                    return
                antes = self.pedidos
                self.turno.wait(self.ajustes["sin_aparato_s"])
                quieto = self.pedidos == antes
            if quieto:
                self._recuperar()

    def _recuperar(self) -> None:
        pass

    # Mandos

    def volumen(self, v: float) -> None:
        """De 0 a 1. Va al cuadrado porque así lo siente el oído."""
        self.meta = min(1.0, max(0.0, float(v))) ** 2

    def pausar(self, si: bool) -> None:
        self.pausada = bool(si)

    def apagar(self, segundos: float) -> None:
        """Baja hasta el silencio desde ya y tira lo que quede en la reserva."""
        with self.turno:
            self.paso = max(self.nivel, 1e-3) / max(1.0, segundos * FS)
            self.soltada = True
            self.turno.notify_all()

    def atraso(self) -> float:
        """Segundos entre lo que se entrega y lo que se oye."""
        return self.hay / FS + self.ajustes["respuesta_s"]

    # El aparato

    def _tomar(self, m: int) -> np.ndarray:
        x, k = np.empty((m, 2), np.float32), 0
        while k < m:
            b = self.cola[0]
            t = min(m - k, len(b) - self.usado)
            x[k: k + t] = b[self.usado: self.usado + t]
            k, self.usado = k + t, self.usado + t
            if self.usado == len(b):
                self.cola.popleft()
                self.usado = 0
        self.hay -= m
        return x

    def sacar(self, n: int) -> np.ndarray:
        """Las próximas `n` muestras. Nunca espera al cálculo: si no hay nada listo, devuelve silencio."""
        y = np.zeros((n, 2), np.float32)
        with self.turno:
            self.pedidos += 1
            callar = self.pausada or self.tapada or self.soltada
            meta = 0.0 if callar else self.meta
            # Al callar solo se gasta lo que dura la rampa: lo demás espera en la reserva
            m = min(n, self.hay, math.ceil(self.nivel / self.paso) if callar else n)
            if m:
                g = self.nivel + (self.paso if meta > self.nivel else -self.paso) * np.arange(1, m + 1, dtype=np.float32)
                g = np.maximum(g, meta) if meta <= self.nivel else np.minimum(g, meta)
                y[:m] = self._tomar(m) * g[:, None]
                self.nivel = float(g[-1])
            if m < n and not callar and self.empezo and not self.fin:
                self.cortes += 1
                self.nivel = 0.0   # al volver sube en rampa
            if self.soltada and (self.nivel <= 0 or not self.hay):
                self.cola.clear()
                self.hay = self.usado = 0
            self.turno.notify_all()
        return y

    def cerrar(self) -> None:
        """Espera a que suene lo que queda."""
        self.fin = True
        limite = time.monotonic() + self.hay / FS + 5
        while time.monotonic() < limite:
            with self.turno:
                if not self.hay:
                    break
                self.turno.wait(0.2)
        self._cerrar_aparato()

    def _cerrar_aparato(self) -> None:
        pass


def _salidas(sd) -> list[tuple[int, str]]:
    """Aparatos con nombre completo. DirectSound acepta cualquier frecuencia y no corta los nombres."""
    for api in sd.query_hostapis():
        if "DirectSound" in api["name"]:
            todos = [(i, sd.query_devices(i)) for i in api["devices"] if i != api["default_output_device"]]
            return [(i, d["name"]) for i, d in todos if d["max_output_channels"] >= 2]
    return [(i, d["name"]) for i, d in enumerate(sd.query_devices()) if d["max_output_channels"] >= 2]


def aparatos() -> list[str]:
    import sounddevice as sd

    return list(dict.fromkeys(nombre for _, nombre in _salidas(sd)))


class Parlantes(Salida):
    """Salida real con sounddevice."""

    def __init__(self, ajustes: dict | None = None, volumen: float = 1.0):
        import sounddevice

        super().__init__(ajustes)
        self.sd, self.cambio = sounddevice, threading.Lock()
        self.volumen(volumen)
        self.nivel = self.meta
        self._abrir()

    def _numero(self):
        pedido = self.ajustes["salida"]
        if pedido is None or isinstance(pedido, int):
            return pedido
        for i, nombre in _salidas(self.sd):
            if pedido.lower() in nombre.lower():
                return i
        raise ValueError(f"No encuentro el aparato de sonido '{pedido}'")

    def _abrir(self) -> None:
        self.s = self.sd.OutputStream(samplerate=FS, channels=2, dtype="float32", device=self._numero(),
                                      latency=self.ajustes["respuesta_s"], callback=self._pedido)
        self.s.start()
        self.espera_s = float(self.s.latency)

    def _pedido(self, destino, n, tiempo, estado) -> None:
        self.cortes += bool(estado.output_underflow) and self.empezo
        destino[:] = self.sacar(n)

    def _reabrir(self) -> None:
        try:
            self.s.close(ignore_errors=True)
        except Exception:   # ya estaba cerrada
            pass
        self.sd._terminate()     # sin esto no se ven los aparatos nuevos
        self.sd._initialize()
        self._abrir()

    def _recuperar(self) -> None:
        """Por ejemplo, se desconectaron los audífonos: prueba el mismo aparato y luego el de Windows."""
        with self.cambio:
            for intento in range(6):
                if self.soltada:
                    return
                try:
                    if intento == 3:
                        self.ajustes["salida"] = None
                    return self._reabrir()
                except (self.sd.PortAudioError, ValueError):
                    if intento == 5:
                        raise
                    time.sleep(1)

    def cambiar(self, aparato) -> None:
        """Pasa a otro aparato sin perder lo que hay en la reserva. Si no abre, vuelve al anterior."""
        with self.cambio:
            anterior, self.tapada = self.ajustes["salida"], True
            time.sleep(self.ajustes["respuesta_s"] + self.ajustes["rampa_s"])
            try:
                self.ajustes["salida"] = aparato
                self._reabrir()
            except (self.sd.PortAudioError, ValueError):
                self.ajustes["salida"] = anterior
                self._reabrir()
                raise
            finally:
                self.tapada = False

    def atraso(self) -> float:
        return self.hay / FS + self.espera_s

    def _cerrar_aparato(self) -> None:
        with self.cambio:
            self.s.stop()    # espera a que suene lo que queda
            self.s.close()


class Muda(Salida):
    """Para ensayar sin parlantes: pide sonido al ritmo del reloj, como un aparato, y mide cuánto se atrasó en atenderse."""

    def __init__(self, ajustes: dict | None = None, volumen: float = 1.0, bloque: int = 1024, guardar=None, velocidad: float = 1.0):
        super().__init__(ajustes)
        self.bloque, self.guardar, self.velocidad, self.peor_s, self.abierta = bloque, guardar, velocidad, 0.0, True
        self.volumen(volumen)
        self.nivel = self.meta
        self.hilo = threading.Thread(target=self._reloj, name="muda", daemon=True)
        self.hilo.start()

    def _reloj(self) -> None:
        t0, n = time.perf_counter(), 0
        while self.abierta:
            n += self.bloque
            espera = t0 + n / FS / self.velocidad - time.perf_counter()
            if espera > 0:
                time.sleep(espera)
            x = self.sacar(self.bloque)
            tarde = time.perf_counter() - (t0 + n / FS / self.velocidad)
            if self.empezo:
                self.peor_s = max(self.peor_s, tarde)
            if tarde > self.ajustes["respuesta_s"]:   # un aparato real se habría quedado sin datos
                self.cortes += self.empezo
                t0, n = time.perf_counter(), 0
            if self.guardar:
                self.guardar(x)

    def cambiar(self, aparato) -> None:
        self.ajustes["salida"] = aparato

    def _cerrar_aparato(self) -> None:
        self.abierta = False
        self.hilo.join(2)


CABEZA = struct.Struct("<cI")     # qué viene (a: audio, j: orden) y cuántos bytes
AVISO_S = 0.05                    # cada cuánto el proceso del sonido cuenta cuánto gastó
JUNTAR_S = 0.5                    # sonido que se junta antes de empezar, para no arrancar con un corte


class Aparte:
    """La salida en otro proceso. Desde aquí se ve igual que `Parlantes`, pero sigue sonando aunque este proceso se congele."""

    def __init__(self, ajustes: dict | None = None, volumen: float = 1.0, muda: bool = False):
        from dj_auto import canal

        self.ajustes = AJUSTES | (ajustes or {})
        self.cupo = int(self.ajustes["latencia_s"] * FS)
        self.turno, self.lapiz = threading.Condition(), threading.Lock()
        self.entregado = self.gastado = self.cortes = 0
        self.peor_s = 0.0 if muda else None
        self.soltada, self.fallo, self.espera_s = False, "", None
        self.respuestas: dict[int, str] = {}
        self.cambios = 0
        puestos = {k: self.ajustes[k] for k in AJUSTES}
        self.p = subprocess.Popen([canal.python(), "-X", "utf8", "-m", "dj_auto.motor.salida", json.dumps(puestos | {"volumen": volumen, "muda": muda})],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.oye = threading.Thread(target=self._escuchar, name="sonido", daemon=True)
        self.oye.start()
        with self.turno:
            self.turno.wait_for(lambda: self.espera_s is not None or self.fallo, 30)
        if self.espera_s is None:
            self.p.kill()
            raise RuntimeError(self.fallo or "el sonido no respondió")

    def _escuchar(self) -> None:
        for linea in self.p.stdout:
            x = json.loads(linea)
            with self.turno:
                for k, v in x.items():
                    if k == "cambio":
                        self.respuestas[v[0]] = v[1]
                    else:
                        setattr(self, k, v)
                self.turno.notify_all()
        with self.turno:
            self.fallo = self.fallo or "el proceso del sonido terminó"
            self.turno.notify_all()

    def _mandar(self, tipo: bytes, datos) -> None:
        try:
            with self.lapiz:
                self.p.stdin.write(CABEZA.pack(tipo, len(datos)))
                self.p.stdin.write(datos)
                self.p.stdin.flush()
        except (OSError, ValueError):   # ya terminó; `escribir` lo cuenta
            pass

    def _orden(self, **datos) -> None:
        self._mandar(b"j", json.dumps(datos).encode())

    def escribir(self, x: np.ndarray) -> None:
        with self.turno:
            self.turno.wait_for(lambda: self.soltada or self.fallo or self.entregado - self.gastado < self.cupo)
            if self.soltada:
                return
            if self.fallo:
                raise RuntimeError(self.fallo)
            self.entregado += len(x)
        self._mandar(b"a", np.ascontiguousarray(x, np.float32).tobytes())

    def volumen(self, v: float) -> None:
        self._orden(volumen=v)

    def pausar(self, si: bool) -> None:
        self._orden(pausar=bool(si))

    def apagar(self, segundos: float) -> None:
        with self.turno:
            self.soltada = True
            self.turno.notify_all()
        self._orden(apagar=segundos)

    def cambiar(self, aparato) -> None:
        with self.turno:
            self.cambios += 1
            n = self.cambios
        self._orden(cambiar=aparato, n=n)
        with self.turno:
            self.turno.wait_for(lambda: n in self.respuestas or self.fallo, 15)
            error = self.respuestas.pop(n, self.fallo or "el aparato no respondió")
        if error:
            raise ValueError(error)
        self.ajustes["salida"] = aparato

    def atraso(self) -> float:
        return max(0, self.entregado - self.gastado) / FS + (self.espera_s or 0.0)

    def cerrar(self) -> None:
        """Espera a que suene lo que queda."""
        self._orden(cerrar=True)
        try:
            self.p.wait(self.cupo / FS + 10)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait(5)
        self.oye.join(5)     # así las últimas cuentas ya están


def _proceso(puestos: dict) -> None:
    """El proceso del sonido: recibe audio y órdenes por stdin, y cuenta por stdout cuánto gastó."""
    # Se habla por copias: lo que impriman las librerías no se mezcla con las cuentas, y ninguna mira la entrada ocupada
    entrada, salida, candado = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "w", encoding="utf-8"), threading.Lock()
    nada = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nada, 0)
    os.dup2(2, 1)

    def contar(**x):
        with candado:
            salida.write(json.dumps(x) + "\n")
            salida.flush()

    try:
        import psutil

        if hasattr(psutil, "HIGH_PRIORITY_CLASS"):
            psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)   # gasta muy poco, pero no puede esperar
        volumen, muda = puestos.pop("volumen"), puestos.pop("muda")
        s = (Muda if muda else Parlantes)(puestos, volumen)
    except Exception as x:
        return contar(fallo=f"{type(x).__name__}: {x}")
    s.cupo = 1 << 62     # quien entrega ya cuenta cuánto cabe: leer nunca espera
    recibido, previas, fin = 0, [], threading.Event()

    def entregar(x):
        nonlocal recibido
        with s.turno:        # así la cuenta nunca ve el audio en un lado y no en el otro
            recibido += len(x)
            s.escribir(x)

    def empezar():
        nonlocal previas
        if previas:
            entregar(np.concatenate(previas))
        previas = None

    def cuentas():
        antes, desde = -1, time.monotonic()
        while not fin.wait(AVISO_S):
            with s.turno:
                gastado = recibido - s.hay
            contar(gastado=gastado, cortes=int(s.cortes), **({"peor_s": round(s.peor_s, 4)} if muda else {}))
            if s.pedidos != antes:
                antes, desde = s.pedidos, time.monotonic()
            elif time.monotonic() - desde > s.ajustes["sin_aparato_s"] and not s.tapada:   # el aparato dejó de pedir
                try:
                    s._recuperar()
                    desde = time.monotonic()
                except Exception as x:
                    contar(fallo=f"{type(x).__name__}: {x}")
                    os._exit(1)

    def cambiar(aparato, n):
        try:
            s.cambiar(aparato)
            contar(cambio=[n, ""], espera_s=getattr(s, "espera_s", 0.0))
        except Exception as x:
            contar(cambio=[n, str(x)])

    contar(espera_s=getattr(s, "espera_s", 0.0))
    threading.Thread(target=cuentas, daemon=True).start()
    pedido = False
    while len(cabeza := entrada.read(CABEZA.size)) == CABEZA.size:
        tipo, largo = CABEZA.unpack(cabeza)
        datos = entrada.read(largo)
        if len(datos) < largo:
            break
        if tipo == b"a":
            x = np.frombuffer(datos, np.float32).reshape(-1, 2)
            if previas is None:
                entregar(x)
            else:
                previas.append(x)
                if sum(map(len, previas)) >= JUNTAR_S * FS:
                    empezar()
            continue
        x = json.loads(datos)
        if "volumen" in x:
            s.volumen(x["volumen"])
        elif "pausar" in x:
            s.pausar(x["pausar"])
        elif "apagar" in x:
            previas = None
            s.apagar(x["apagar"])
        elif "cambiar" in x:
            threading.Thread(target=cambiar, args=(x["cambiar"], x["n"]), daemon=True).start()
        elif "cerrar" in x:
            pedido = True
            break
    if pedido:
        empezar()
    else:                    # el motor murió: se apaga suave lo que quede
        s.apagar(0.5)
    s.cerrar()
    fin.set()
    contar(gastado=recibido, cortes=int(s.cortes), **({"peor_s": round(s.peor_s, 4)} if muda else {}))
    salida.flush()
    os._exit(0)


if __name__ == "__main__":
    _proceso(json.loads(sys.argv[1]))
