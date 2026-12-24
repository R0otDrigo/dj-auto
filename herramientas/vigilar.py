"""Corre un comando y lo detiene antes de que la PC se congele.

Uso: python herramientas/vigilar.py <comando y argumentos>
Mide cada medio segundo. Si algo pasa su límite 3 veces seguidas, cierra el comando y todo lo que abrió.
"""

import subprocess
import sys
import time

import psutil

RAM_LIBRE_GB = 5.0      # siempre queda esto para Windows y lo que el usuario tenga abierto
VIDEO_LIBRE_MB = 700    # sin este margen, Windows usa la RAM como memoria de video y todo se traba
TEMPERATURA = 86        # grados de la tarjeta


def tarjeta() -> tuple[int, int, int]:
    """Memoria libre en MB, temperatura y uso en %. Si no hay tarjeta, valores que no molestan."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.free,temperature.gpu,utilization.gpu", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=5)
        a, b, c = r.stdout.splitlines()[0].split(",")
        return int(a), int(b), int(c)
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return 10**6, 0, 0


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


def main() -> int:
    p = subprocess.Popen(sys.argv[1:], creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    ram, video, calor, uso, cpu, malas, motivo = 1e9, 10**6, 0, 0, 0.0, 0, ""
    psutil.cpu_percent()
    try:
        while p.poll() is None:
            r = psutil.virtual_memory().available / 2**30
            v, t, u = tarjeta()
            ram, video, calor, uso, cpu = min(ram, r), min(video, v), max(calor, t), max(uso, u), max(cpu, psutil.cpu_percent())
            motivo = (f"quedan {r:.1f} GB de RAM" if r < RAM_LIBRE_GB else f"quedan {v} MB de video" if v < VIDEO_LIBRE_MB
                      else f"tarjeta a {t} grados" if t > TEMPERATURA else "")
            malas = malas + 1 if motivo else 0
            if malas >= 3:
                cerrar(p)
                print(f"DETENIDO: {motivo}", flush=True)
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        cerrar(p)
    codigo = p.wait()
    print(f"[vigilante] mínimo libre: {ram:.1f} GB de RAM y {video} MB de video. Máximo: {calor} grados, tarjeta {uso} %, procesador {cpu:.0f} %", flush=True)
    return 3 if malas >= 3 else codigo


if __name__ == "__main__":
    sys.exit(main())
