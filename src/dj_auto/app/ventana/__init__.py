"""El programa de Windows: una ventana propia, sin internet. `abrir()` la muestra y no vuelve hasta cerrarla."""

from __future__ import annotations

import sys


def abrir(muda: bool = False) -> int:
    from dj_auto import ajustes, config

    if sys.stderr is None:   # abierto con doble clic: los fallos van a un archivo
        sys.stdout = sys.stderr = open(ajustes.registros() / "ventana.log", "w", encoding="utf-8", errors="replace", buffering=1)

    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox

    from dj_auto.app.ventana import estilo
    from dj_auto.app.ventana.principal import Ventana
    from dj_auto.app.ventana.proceso import modulo

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DJAuto.Ventana")   # icono propio en la barra de tareas
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("DJ AUTO")
    app.setDesktopFileName("dj-auto")      # en Linux: une la ventana con su icono
    app.setStyle("Fusion")
    app.setWindowIcon(estilo.icono())
    app.setQuitOnLastWindowClosed(False)   # el motor todavía baja el volumen
    una = QLockFile(str(ajustes.registros() / "ventana.lock"))
    if not una.tryLock(200):
        QMessageBox.information(None, "DJ AUTO", "DJ AUTO ya está abierto.")
        return 1
    v = Ventana(config.cargar(), modulo("dj_auto.motor.servicio", "--muda") if muda else None)
    v.show()
    codigo = app.exec()
    v.motor.matar()   # por si se salió por otro camino: nada queda detrás
    una.unlock()
    return codigo
