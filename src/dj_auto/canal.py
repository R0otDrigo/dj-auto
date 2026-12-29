"""La ventana y sus procesos se hablan con una línea JSON por mensaje.

En los procesos, stdout queda solo para eso: lo que impriman otras partes va a un archivo de `registros/`.
"""

from __future__ import annotations

import faulthandler
import json
import os
import sys
import threading
import time
from collections import deque

import numpy as np

REGISTRO_MAX = 1_000_000    # bytes; al pasar esto se guarda el anterior y empieza otro


def _simple(x):
    if isinstance(x, np.generic):
        return x.item()
    if isinstance(x, np.ndarray):
        return x.tolist()
    return str(x)


class Canal(threading.Thread):
    """Escribe sin frenar a nadie. Si la ventana está trabada y no lee, del estado se guarda solo el último."""

    def __init__(self, salida, al_cortarse=lambda: None, cupo: int = 500):
        super().__init__(name="canal", daemon=True)
        self.salida, self.al_cortarse = salida, al_cortarse
        self.cola, self.ultimo, self.hay, self.escribiendo, self.roto = deque(maxlen=cupo), None, threading.Condition(), False, False
        self.start()

    def __call__(self, evento: str, **datos) -> None:
        with self.hay:
            if evento == "estado":
                self.ultimo = datos
            else:
                self.cola.append({"evento": evento} | datos)
            self.hay.notify_all()

    def run(self) -> None:
        while True:
            with self.hay:
                while not self.cola and self.ultimo is None:
                    self.hay.wait()
                if self.cola:
                    x = self.cola.popleft()
                else:
                    x, self.ultimo = {"evento": "estado"} | self.ultimo, None
                self.escribiendo = True
            try:
                self.salida.write(json.dumps(x, default=_simple) + "\n")
                self.salida.flush()
            except (OSError, ValueError):   # la ventana ya no existe
                self.roto = True
                self.al_cortarse()
                return
            finally:
                with self.hay:
                    self.escribiendo = False
                    self.hay.notify_all()

    def vaciar(self, segundos: float = 1.0) -> None:
        limite = time.monotonic() + segundos
        with self.hay:
            while (self.cola or self.escribiendo) and not self.roto and time.monotonic() < limite:
                self.hay.wait(0.1)


def abrir(nombre: str):
    """Separa los canales de la ventana y manda lo demás al registro. Devuelve (entrada, salida)."""
    from dj_auto.ajustes import registros

    ruta = registros() / f"{nombre}.log"
    try:
        if ruta.exists() and ruta.stat().st_size > REGISTRO_MAX:
            ruta.replace(ruta.with_suffix(".anterior.log"))
        registro = open(ruta, "a", encoding="utf-8", errors="replace", buffering=1)
    except OSError:   # otro programa lo tiene abierto
        registro = open(registros() / f"{nombre}-{os.getpid()}.log", "a", encoding="utf-8", errors="replace", buffering=1)
    # Windows bloquea a quien mire la entrada mientras otro hilo espera leerla, y varias librerías la miran al cargarse:
    # se lee por una copia y la original queda apuntando a nada
    entrada, salida = os.fdopen(os.dup(0), encoding="utf-8", errors="replace"), os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    nada = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nada, 0)
    os.close(nada)
    for fd in (1, 2):   # también lo que escriben las librerías en C y los programas que se abran desde aquí
        os.dup2(registro.fileno(), fd)
    sys.stdout = sys.stderr = registro
    faulthandler.enable(registro)
    print(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} {nombre} {os.getpid()}")
    return entrada, salida


def seguir_a(pid: int, al_terminar) -> None:
    """Avisa cuando ese proceso deja de existir, aunque haya muerto de golpe."""
    import psutil

    def esperar():
        try:
            p = psutil.Process(pid)
            while p.is_running() and p.status() != psutil.STATUS_ZOMBIE:     # en Linux, uno que ya murió puede seguir en la lista
                try:
                    p.wait(1)
                except psutil.TimeoutExpired:
                    pass
        except psutil.Error:
            pass
        al_terminar()

    threading.Thread(target=esperar, name="padre", daemon=True).start()


_grupo = None


def atar_hijos() -> None:
    """Windows cierra lo que este proceso haya abierto cuando él termine, sea como sea."""
    global _grupo
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes as w

    class Basico(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("banderas", w.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                    ("e", w.DWORD), ("f", ctypes.c_size_t), ("g", w.DWORD), ("h", w.DWORD)]

    class Extendido(ctypes.Structure):
        _fields_ = [("basico", Basico), ("io", ctypes.c_uint64 * 6), ("memoria", ctypes.c_size_t * 4)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = k.GetCurrentProcess.restype = w.HANDLE
    k.CreateJobObjectW.argtypes = [w.LPVOID, w.LPCWSTR]
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    datos = Extendido()
    datos.basico.banderas = 0x2000 | 0x800   # cerrar todo al soltar el grupo; solo el sonido puede pedir quedarse fuera
    _grupo = k.CreateJobObjectW(None, None)
    if not (k.SetInformationJobObject(_grupo, 9, ctypes.byref(datos), ctypes.sizeof(datos))
            and k.AssignProcessToJobObject(_grupo, k.GetCurrentProcess())):
        print("No se pudo atar a los procesos hijos")


def tomar_sonido() -> str:
    """Desde ahora solo suena quien tenga este turno. Un sonido que quedó sin motor lo mira, y se calla si cambió."""
    from dj_auto.config import carpeta_datos

    turno, p = f"{os.getpid()}-{time.time_ns()}", carpeta_datos() / "sonido.turno"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(turno, "utf-8")
    except OSError:   # sin turno no hay respaldo, pero sí sonido
        return ""
    return turno


def turno_sonido() -> str:
    from dj_auto.config import carpeta_datos

    try:
        return (carpeta_datos() / "sonido.turno").read_text("utf-8")
    except OSError:
        return ""


def python() -> str:
    """El Python sin ventana gráfica, para que los procesos tengan stdin y stdout aunque se abra con pythonw."""
    p = os.path.join(os.path.dirname(sys.executable), "python.exe")
    return p if os.path.exists(p) else sys.executable
