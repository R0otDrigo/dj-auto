"""Corre un comando y lo detiene antes de que la PC se congele.

Uso: python herramientas/vigilar.py <comando y argumentos>
Mira la RAM varias veces por segundo y la tarjeta de video en otro hilo, porque consultarla puede ser lento.
Si algo pasa su límite, cierra el comando y todo lo que abrió. En Windows, si el vigilante muere, el comando también.
Solo corre un trabajo pesado a la vez: si hay otro, espera su turno. Si otro programa tiene la memoria ocupada, espera a que haya espacio.
"""

import ctypes
import os
import subprocess
import sys
import tempfile
import threading
import time

import psutil

TOTAL_GB = psutil.virtual_memory().total / 2**30
# Con 32 GB o más son 5, 2,5 y 7,5. En una PC con menos memoria se guarda la misma parte del total
RAM_LIBRE_GB = min(5.0, 0.16 * TOTAL_GB)      # siempre queda esto para Windows y lo que el usuario tenga abierto
RAM_MINIMA_GB = min(2.5, 0.08 * TOTAL_GB)     # por debajo de esto se cierra sin esperar
RAM_PARA_EMPEZAR_GB = min(7.5, 0.24 * TOTAL_GB)  # con menos que esto no vale la pena empezar: se cortaría a la mitad
ESPERA_MEMORIA_S = 1800  # cuánto espera a que haya espacio antes de rendirse
RAM_ESPERA_S = 1.0      # tiempo seguido bajo RAM_LIBRE_GB que se tolera
VIDEO_LIBRE_MB = 700    # sin este margen, Windows usa la RAM como memoria de video y todo se traba
TEMPERATURA = 86        # grados de la tarjeta
SIN_RESPUESTA_S = 10.0  # si la tarjeta deja de contestar tanto tiempo, se toma como peligro


def tarjeta() -> tuple[int, int, int] | None:
    """Memoria libre en MB, temperatura y uso en %. None si no contesta."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.free,temperature.gpu,utilization.gpu", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=5)
        a, b, c = r.stdout.splitlines()[0].split(",")
        return int(a), int(b), int(c)
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


class Tarjeta(threading.Thread):
    """Consulta la tarjeta cada medio segundo y guarda el motivo si hay peligro."""

    def __init__(self):
        super().__init__(daemon=True)
        self.video, self.calor, self.uso, self.malas, self.problema = 10**6, 0, 0, 0, ""
        self.ultima = time.monotonic() if self.leer() else None  # None: este equipo no tiene tarjeta

    def leer(self) -> bool:
        x = tarjeta()
        if x is None:
            return False
        v, t, u = x
        self.video, self.calor, self.uso = min(self.video, v), max(self.calor, t), max(self.uso, u)
        motivo = f"quedan {v} MB de video" if v < VIDEO_LIBRE_MB else f"tarjeta a {t} grados" if t > TEMPERATURA else ""
        self.malas = self.malas + 1 if motivo else 0
        if self.malas >= 3:
            self.problema = motivo
        return True

    def run(self):
        while self.ultima is not None:
            if self.leer():
                self.ultima = time.monotonic()
            time.sleep(0.5)

    def peligro(self) -> str:
        if self.ultima is not None and time.monotonic() - self.ultima > SIN_RESPUESTA_S:
            return "la tarjeta de video dejó de contestar"
        return self.problema


def atar(p: subprocess.Popen):
    """Une el comando y todos sus hijos a este proceso: Windows los cierra cuando el vigilante termina o muere."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes as w

    class Basico(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("banderas", w.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                    ("e", w.DWORD), ("f", ctypes.c_size_t), ("g", w.DWORD), ("h", w.DWORD)]

    class Extendido(ctypes.Structure):
        _fields_ = [("basico", Basico), ("io", ctypes.c_uint64 * 6), ("memoria", ctypes.c_size_t * 4)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.CreateJobObjectW.argtypes = [w.LPVOID, w.LPCWSTR]
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    grupo, datos = k.CreateJobObjectW(None, None), Extendido()
    datos.basico.banderas = 0x2000  # cerrar todo al soltar el grupo
    if not (grupo and k.SetInformationJobObject(grupo, 9, ctypes.byref(datos), ctypes.sizeof(datos))
            and k.AssignProcessToJobObject(grupo, int(p._handle))):
        print("[vigilante] aviso: no se pudo atar el comando; se vigila igual", flush=True)
        return None
    return grupo


def cerrar(p: subprocess.Popen) -> None:
    try:
        todos = psutil.Process(p.pid).children(recursive=True) + [psutil.Process(p.pid)]
    except psutil.NoSuchProcess:
        return
    for x in todos:
        try:
            x.kill()
        except psutil.NoSuchProcess:
            pass


def turno():
    """Espera a que termine el otro trabajo pesado. El turno se suelta solo al cerrar este programa, aunque se caiga."""
    if sys.platform != "win32" or os.environ.get("DJ_AUTO_TURNO"):   # lo llamó otro trabajo que ya tiene el turno
        return None
    import msvcrt

    f, avisado, t0 = open(os.path.join(tempfile.gettempdir(), "dj-auto-turno.lock"), "a+b"), False, time.monotonic()
    while True:
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            os.environ["DJ_AUTO_TURNO"] = "1"
            if avisado:
                print(f"[vigilante] esperó su turno {time.monotonic() - t0:.0f} s", flush=True)
            return f
        except OSError:
            if not avisado:
                print("[vigilante] hay otro trabajo pesado: esperando turno", flush=True)
                avisado = True
            time.sleep(0.5)


def espacio(necesita: float, espera_s: float = ESPERA_MEMORIA_S) -> bool:
    """Espera a que haya memoria libre para empezar. False si se acabó la espera."""
    libre, t0, avisado = lambda: psutil.virtual_memory().available / 2**30, time.monotonic(), False
    while libre() < necesita:
        if time.monotonic() - t0 >= espera_s:
            return False
        if not avisado:
            print(f"[vigilante] quedan {libre():.1f} GB de RAM: espero a tener {necesita:.1f}", flush=True)
            avisado = True
        time.sleep(1)
    return True


def main() -> int:
    dentro = os.environ.get("DJ_AUTO_TURNO")   # lo llamó otro trabajo vigilado, que ya miró la memoria
    mio = turno()  # noqa: F841  se suelta al terminar este proceso
    necesita = float(os.environ.get("DJ_AUTO_RAM_GB", RAM_PARA_EMPEZAR_GB))
    if not dentro and not espacio(necesita):
        print(f"NO EMPEZÓ: otro programa ocupa la memoria (hacen falta {necesita:.1f} GB libres)", flush=True)
        return 4
    t = Tarjeta()
    t.start()
    # Nace en pausa: así ningún hijo alcanza a salir antes de quedar atado
    pausa = 0x4 if sys.platform == "win32" else 0
    p = subprocess.Popen(sys.argv[1:], creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) | pausa)
    grupo = atar(p)  # noqa: F841  se suelta al terminar este proceso
    if pausa:
        psutil.Process(p.pid).resume()
    ram, cpu, bajo, motivo = 1e9, 0.0, None, ""
    psutil.cpu_percent()
    try:
        while p.poll() is None:
            r, ahora = psutil.virtual_memory().available / 2**30, time.monotonic()
            ram, cpu = min(ram, r), max(cpu, psutil.cpu_percent())
            bajo = (bajo or ahora) if r < RAM_LIBRE_GB else None
            motivo = f"quedan {r:.1f} GB de RAM" if r < RAM_MINIMA_GB or (bajo and ahora - bajo >= RAM_ESPERA_S) else t.peligro()
            if motivo:
                cerrar(p)
                print(f"DETENIDO: {motivo}", flush=True)
                break
            time.sleep(0.15)
    except KeyboardInterrupt:
        cerrar(p)
    codigo = p.wait()
    print(f"[vigilante] mínimo libre: {ram:.1f} GB de RAM y {t.video} MB de video. Máximo: {t.calor} grados, tarjeta {t.uso} %, procesador {cpu:.0f} %", flush=True)
    return 3 if motivo else codigo


if __name__ == "__main__":
    sys.exit(main())
