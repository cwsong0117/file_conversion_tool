"""Single-instance support: a second launch (e.g. from Explorer's context menu) hands its files to the running window."""

from __future__ import annotations

import ctypes
import getpass
import json
import logging
import sys
import time

from PySide6.QtCore import QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .. import APP_ID
from ..core.paths import data_dir

log = logging.getLogger("fileconverter")
ERROR_ALREADY_EXISTS = 183


def _server_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return f"{APP_ID}-{''.join(ch for ch in user if ch.isalnum())}"


class SingleInstance(QObject):
    files_received = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.name = _server_name()
        self._mutex = None
        self._lock: QLockFile | None = None
        self._server: QLocalServer | None = None

    def is_primary(self) -> bool:
        """Claim primary status before opening the local server."""
        if sys.platform.startswith("linux"):
            self._lock = QLockFile(str(data_dir() / "converter.lock"))
            self._lock.setStaleLockTime(0)
            return self._lock.tryLock(0)
        if sys.platform != "win32":
            return True
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        self._mutex = kernel32.CreateMutexW(None, False, f"Local\\{self.name}")
        return ctypes.get_last_error() != ERROR_ALREADY_EXISTS

    def send(self, paths: list[str], wait: float = 5.0) -> bool:
        """Send file paths to the primary instance; retries while it is still starting."""
        payload = json.dumps({"files": paths}).encode("utf-8")
        if sys.platform == "win32":
            try:
                ctypes.windll.user32.AllowSetForegroundWindow(-1)
            except Exception:
                pass
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            sock = QLocalSocket()
            sock.connectToServer(self.name)
            if sock.waitForConnected(400):
                sock.write(payload)
                sock.flush()
                sock.waitForBytesWritten(2000)
                sock.disconnectFromServer()
                return True
            time.sleep(0.2)
        return False

    def listen(self) -> None:
        QLocalServer.removeServer(self.name)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.UserAccessOption)
        if not self._server.listen(self.name):
            log.warning("single-instance server could not listen: %s", self._server.errorString())
            return
        self._server.newConnection.connect(self._on_connection)

    def _on_connection(self) -> None:
        while self._server and self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            buf = bytearray()

            def read(s=sock, b=buf):
                b.extend(bytes(s.readAll()))

            def done(s=sock, b=buf):
                read()
                try:
                    data = json.loads(b.decode("utf-8") or "{}")
                    files = [str(f) for f in data.get("files", [])]
                except ValueError:
                    files = []
                self.files_received.emit(files)
                s.deleteLater()

            sock.readyRead.connect(read)
            sock.disconnected.connect(done)
