"""Abre el programa sin consola: `pythonw -m dj_auto.app`."""

import sys

from dj_auto.app.ventana import abrir

if __name__ == "__main__":
    sys.exit(abrir("--muda" in sys.argv))
