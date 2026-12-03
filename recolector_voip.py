import json
import socket
import threading
import time
from collections import deque
from datetime import datetime, timezone


def ahora_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class RecolectorVoIP:
    """Escucha eventos de Asterisk AMI por TCP y mantiene estado de llamadas."""

    def __init__(
        self,
        host="127.0.0.1",
        port=5038,
        usuario="monitor",
        password="monitor123",
        max_recientes=20,
        on_change=None,
    ):
        self.host = host
        self.port = port
        self.usuario = usuario
        self.password = password
        self.on_change = on_change

        self._lock = threading.Lock()
        self._detener = threading.Event()
        self._hilo = None
        self._conectado = False
        self._activas = {}
        self._recientes = deque(maxlen=max_recientes)

    def iniciar(self):
        if self._hilo and self._hilo.is_alive():
            return
        self._detener.clear()
        self._hilo = threading.Thread(target=self._bucle_ami, daemon=True)
        self._hilo.start()

    def detener(self):
        self._detener.set()

    def _bucle_ami(self):
        while not self._detener.is_set():
            sock = None
            try:
                sock = socket.create_connection((self.host, self.port), timeout=5)
                sock.recv(1024)
                login = (
                    f"Action: Login\r\n"
                    f"Username: {self.usuario}\r\n"
                    f"Secret: {self.password}\r\n\r\n"
                )
                sock.sendall(login.encode())
                sock.settimeout(2.0)

                with self._lock:
                    self._conectado = True

                buf = ""
                while not self._detener.is_set():
                    try:
                        chunk = sock.recv(4096)
                    except socket.timeout:
                        continue
                    if not chunk:
                        break
                    buf += chunk.decode("utf-8", errors="replace")
                    while "\r\n\r\n" in buf:
                        bloque, buf = buf.split("\r\n\r\n", 1)
                        self._procesar_bloque(bloque)
            except OSError:
                pass
            finally:
                with self._lock:
                    self._conectado = False
                if sock:
                    try:
                        sock.sendall(b"Action: Logoff\r\n\r\n")
                    except OSError:
                        pass
                    sock.close()
            if not self._detener.is_set():
                time.sleep(3)

    def _procesar_bloque(self, bloque):
        datos = {}
        for linea in bloque.splitlines():
            if ":" in linea:
                k, v = linea.split(":", 1)
                datos[k.strip()] = v.strip()

        evento = datos.get("Event")
        linkedid = datos.get("Linkedid")
        uniqueid = datos.get("Uniqueid")
        if not evento or not linkedid:
            return

        cambio = False
        with self._lock:
            if evento == "Newchannel":
                if linkedid not in self._activas:
                    self._activas[linkedid] = {
                        "call_id": linkedid,
                        "from": datos.get("CallerIDNum", "unknown"),
                        "to": datos.get("Exten", "unknown"),
                        "state": "ringing",
                        "started_at": ahora_utc(),
                        "answered_at": None,
                        "_answered_mono": None,
                        "_channels": set(),
                        "_cause": None,
                    }
                    cambio = True
                if uniqueid:
                    self._activas[linkedid]["_channels"].add(uniqueid)

            elif evento in ("DialEnd", "BridgeEnter"):
                llamada = self._activas.get(linkedid)
                es_respuesta = (
                    evento == "BridgeEnter"
                    or datos.get("DialStatus") == "ANSWER"
                )
                if llamada and es_respuesta and llamada["state"] != "active":
                    llamada["state"] = "active"
                    llamada["answered_at"] = ahora_utc()
                    llamada["_answered_mono"] = time.monotonic()
                    cambio = True

            elif evento == "Hangup":
                llamada = self._activas.get(linkedid)
                if llamada:
                    if uniqueid:
                        llamada["_channels"].discard(uniqueid)
                    if datos.get("Cause-txt"):
                        llamada["_cause"] = datos["Cause-txt"]
                    if not llamada["_channels"]:
                        self._activas.pop(linkedid, None)
                        duracion = 0
                        if llamada["_answered_mono"] is not None:
                            duracion = round(
                                time.monotonic() - llamada["_answered_mono"], 1
                            )
                        self._recientes.appendleft({
                            "call_id": llamada["call_id"],
                            "from": llamada["from"],
                            "to": llamada["to"],
                            "state": "ended",
                            "started_at": llamada["started_at"],
                            "answered_at": llamada["answered_at"],
                            "ended_at": ahora_utc(),
                            "duration_sec": duracion,
                            "cause": llamada["_cause"] or "Unknown",
                        })
                        cambio = True

        if cambio and self.on_change:
            self.on_change(self.obtener_estado_voip())

    def obtener_estado_voip(self):
        with self._lock:
            activas = [
                {
                    "call_id": c["call_id"],
                    "from": c["from"],
                    "to": c["to"],
                    "state": c["state"],
                    "started_at": c["started_at"],
                    "answered_at": c["answered_at"],
                }
                for c in self._activas.values()
            ]
            return {
                "service": "asterisk",
                "ami_connected": self._conectado,
                "active_calls_count": len(activas),
                "active_calls": activas,
                "recent_calls": list(self._recientes),
                "observed_at": ahora_utc(),
            }


if __name__ == "__main__":
    def mostrar(estado):
        print("\n--- Cambio de estado VoIP ---")
        print(json.dumps(estado, indent=2))

    recolector = RecolectorVoIP(on_change=mostrar)
    recolector.iniciar()
    print("Recolector VoIP iniciado. Realiza una llamada 1001 -> 1002 (Ctrl+C para salir)...")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        recolector.detener()
