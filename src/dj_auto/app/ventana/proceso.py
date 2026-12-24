"""Los procesos que abre la ventana: el motor y el que prepara música. Se hablan con líneas JSON y nunca frenan la pantalla."""

from __future__ import annotations

import json
import os

from PySide6.QtCore import QObject, QProcess, Signal

from dj_auto import ajustes, canal


def modulo(nombre: str, *extra: str) -> list[str]:
    """Orden para correr un módulo del programa, atado a esta ventana."""
    return [canal.python(), "-X", "utf8", "-m", nombre, "--padre", str(os.getpid()), *extra]


class Proceso(QObject):
    suceso = Signal(dict)
    murio = Signal(int)     # terminó sin que nadie se lo pidiera
    termino = Signal()

    def __init__(self, orden: list[str], nombre: str, padre=None):
        super().__init__(padre)
        self.orden, self.nombre, self.p, self.resto, self.despedido = orden, nombre, None, b"", False

    def vivo(self) -> bool:
        return self.p is not None and self.p.state() != QProcess.ProcessState.NotRunning

    def abrir(self) -> None:
        if self.vivo():
            return
        self.resto, self.despedido = b"", False
        self.p = p = QProcess(self)
        # Lo que falle antes de que el proceso abra su propio registro
        p.setStandardErrorFile(str(ajustes.registros() / f"arranque-{self.nombre}.log"))
        p.readyReadStandardOutput.connect(lambda: self._leer(p))
        p.finished.connect(lambda codigo, _: self._fin(p, codigo))
        p.errorOccurred.connect(lambda e: e == QProcess.ProcessError.FailedToStart and self._fin(p, -1))
        p.start(self.orden[0], self.orden[1:])

    def enviar(self, orden: str, **datos) -> bool:
        if not self.vivo():
            return False
        self.p.write((json.dumps({"orden": orden} | datos) + "\n").encode())
        return True

    def _leer(self, p: QProcess) -> None:
        *lineas, self.resto = (self.resto + p.readAllStandardOutput().data()).split(b"\n")
        for linea in lineas:
            try:
                x = json.loads(linea)
            except ValueError:   # no debería pasar; una línea rara no tumba la ventana
                continue
            if isinstance(x, dict) and "evento" in x:
                self.suceso.emit(x)

    def _fin(self, p: QProcess, codigo: int) -> None:
        if p is not self.p:
            return
        try:
            self._leer(p)
        except RuntimeError:   # la ventana ya se está destruyendo
            return
        self.p = None
        p.deleteLater()
        if not self.despedido:
            self.murio.emit(codigo)
        self.termino.emit()

    def cerrar(self) -> None:
        """Le pide terminar por las buenas: cierra su entrada."""
        self.despedido = True
        if self.vivo():
            self.enviar("cerrar")
            self.p.closeWriteChannel()

    def matar(self) -> None:
        self.despedido = True
        if self.vivo():
            p = self.p
            p.kill()
            p.waitForFinished(3000)
