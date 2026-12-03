#!/usr/bin/env python3
"""Dashboard LAN y VoIP — Integrante 3 (Khristian, Equipo 4).

Un solo archivo, con ttkbootstrap y json. Consulta las rutas reales
del servidor Flask del Integrante 2:

    GET /api/v1/status   -> estado de Po1 (LAN)
    GET /api/v1/calls    -> llamadas VoIP (activas y recientes)
    GET /api/v1/events   -> historial de Po1

La dirección del backend se configura sin tocar la ventana, de dos
formas (en este orden): variable de entorno MONITOREO_API_URL, o la
constante URL_BACKEND de abajo. Ejemplos:

    MONITOREO_API_URL=http://192.168.40.2:5000 python3 GUI-Dashboard.py
    python3 GUI-Dashboard.py        # usa URL_BACKEND (127.0.0.1:5000)

Estados LAN (lo que devuelve /api/v1/status): "up" con todos los
miembros es ok (verde); "degraded", o menos miembros activos que el
total, es degradado (amarillo); "down" o 0 miembros es caído (rojo);
"stale", "unknown" o sin lectura es sin datos (gris).

Las llamadas en curso no traen duration_sec (el recolector solo lo
calcula al colgar), así que la duración se muestra como "—" mientras
la llamada sigue activa; nunca se exige ese campo.
"""

import json
import os
import urllib.request
from datetime import datetime, timezone

import ttkbootstrap as ttk

# Dirección del backend. Cámbiala aquí o con la variable de entorno
# MONITOREO_API_URL si la GUI corre en otra computadora.
URL_BACKEND = os.environ.get("MONITOREO_API_URL", "http://127.0.0.1:5000")


def ahora():
    """Fecha y hora actual en formato ISO, como la usa el equipo."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fmt_hora(iso):
    if not iso:
        return "—"
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).strftime("%d/%m/%Y %H:%M:%S")
    except ValueError:
        return str(iso)


def estado_lan(datos):
    """Clasifica el estado LAN. 'degraded' es un estado válido, no 'sin datos'."""
    if not isinstance(datos, dict):
        return "sin datos"
    status = str(datos.get("status") or "").lower()
    activos = datos.get("active_members")
    total = datos.get("total_members")
    if activos is None or total is None or status in ("", "unknown", "stale"):
        return "sin datos"
    try:
        activos = int(activos)
        total = int(total)
    except (TypeError, ValueError):
        return "sin datos"
    if status == "down" or activos == 0:
        return "caído"
    if status == "degraded" or activos < total:
        return "degradado"
    return "ok"


def duracion_llamada(llamada):
    """Duración en segundos, o '—' si la llamada sigue en curso.

    Las llamadas activas no traen duration_sec: ese campo solo existe
    cuando la llamada termina. Si trae started_at, se calcula el tiempo
    transcurrido; si no, se muestra '—' en lugar de fallar.
    """
    if llamada.get("duration_sec") is not None:
        return llamada["duration_sec"]
    inicio = llamada.get("started_at")
    if inicio:
        try:
            segundos = (datetime.now(timezone.utc)
                        - datetime.fromisoformat(str(inicio).replace("Z", "+00:00"))).total_seconds()
            return max(0, int(segundos))
        except (TypeError, ValueError):
            pass
    return "—"


COLORES = {"ok": "#15803d", "degradado": "#b45309",
           "caído": "#b91c1c", "sin datos": "#64748b"}


class Dashboard:
    def __init__(self, ventana):
        self.ventana = ventana
        self.ventana.title("Monitoreo LAN y VoIP")
        self.ventana.geometry("900x720")

        # --- Botón Conectar: reintenta la conexión al backend ---
        fila = ttk.Frame(ventana, padding=10)
        fila.pack(fill="x")
        ttk.Button(fila, text="Conectar",
                   command=self.conectar).pack(side="left", padx=3)
        ttk.Label(fila, text=f"Backend: {URL_BACKEND}").pack(side="left")

        # --- Panel LAN ---
        lan = ttk.Labelframe(ventana, text="LAN — EtherChannel Po1", padding=12)
        lan.pack(fill="x", padx=10, pady=5)
        self.etiqueta_lan = ttk.Label(lan, text="", font=("", 13, "bold"))
        self.etiqueta_lan.pack(anchor="w")
        self.texto_lan = ttk.Label(lan, text="")
        self.texto_lan.pack(anchor="w")

        # --- Panel VoIP ---
        voip = ttk.Labelframe(ventana, text="VoIP — Asterisk", padding=12)
        voip.pack(fill="x", padx=10, pady=5)
        self.etiqueta_voip = ttk.Label(voip, text="", font=("", 13, "bold"))
        self.etiqueta_voip.pack(anchor="w")
        self.tabla = ttk.Treeview(voip, columns=("origen", "destino", "estado", "duracion"),
                                  show="headings", height=5)
        for col, titulo in [("origen", "Origen"), ("destino", "Destino"),
                            ("estado", "Estado"), ("duracion", "Duración (s)")]:
            self.tabla.heading(col, text=titulo)
        self.tabla.pack(fill="both", expand=True)

        # --- Panel Historial ---
        hist = ttk.Labelframe(ventana, text="Historial de Po1", padding=12)
        hist.pack(fill="both", expand=True, padx=10, pady=5)
        self.tabla_hist = ttk.Treeview(hist, columns=("fecha", "miembros", "estado"),
                                       show="headings", height=6)
        for col, titulo in [("fecha", "Fecha"), ("miembros", "Miembros"),
                            ("estado", "Estado")]:
            self.tabla_hist.heading(col, text=titulo)
        self.tabla_hist.pack(fill="both", expand=True)

        self.aviso = ttk.Label(ventana, text="", padding=10)
        self.aviso.pack(fill="x")
        self._job = None
        ventana.protocol("WM_DELETE_WINDOW", self._cerrar)
        self.actualizar()  # primera actualización al abrir

    def _cerrar(self):
        """Al cerrar la ventana, cancela el ciclo de actualización."""
        if self._job is not None:
            try:
                self.ventana.after_cancel(self._job)
            except Exception:
                pass
        self.ventana.destroy()

    def conectar(self):
        """Botón Conectar: (re)conecta al backend configurado."""
        self.actualizar()

    def leer(self, ruta):
        """Lee un JSON del backend. Si algo falla, regresa None."""
        try:
            with urllib.request.urlopen(URL_BACKEND + ruta, timeout=3) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

    def actualizar(self):
        """Actualiza los tres paneles y se vuelve a llamar en 5 segundos."""
        if not self.ventana.winfo_exists():
            return  # la ventana ya se cerró; no se programa otro ciclo
        lan = self.leer("/api/v1/status")
        voip = self.leer("/api/v1/calls")
        eventos = self.leer("/api/v1/events")
        fallos = [nombre for nombre, datos in
                  (("LAN", lan), ("VoIP", voip), ("historial", eventos)) if datos is None]
        self.aviso.config(text="" if not fallos else
                          "No se pudo conectar a: " + ", ".join(fallos) + ". "
                          "Revisa que el servidor esté corriendo y que la dirección sea la correcta.")

        if lan:
            estado = estado_lan(lan)
            activos = lan.get("active_members", "—")
            total = lan.get("total_members", "—")
            self.etiqueta_lan.config(text=f"Po1: {estado}  {activos}/{total} miembros",
                                     foreground="white", background=COLORES[estado])
            # Solo el conteo: el JSON no dice qué puerto cayó, así que no
            # se inventa qué miembro está abajo.
            self.texto_lan.config(text=f"{lan.get('device', '—')} — {lan.get('interface', '—')} | "
                                       f"Observado: {fmt_hora(lan.get('observed_at'))}")
        else:
            self.etiqueta_lan.config(text="Po1: sin datos", foreground="white",
                                     background=COLORES["sin datos"])
            self.texto_lan.config(text="Sin datos de LAN.")

        if voip:
            ami = "conectado" if voip.get("ami_connected") else "sin conexión"
            activas = voip.get("active_calls") or []
            recientes = voip.get("recent_calls") or []
            conteo = voip.get("active_calls_count", len(activas))
            self.etiqueta_voip.config(text=f"AMI: {ami} — {conteo} llamada(s) activa(s)")
            for item in self.tabla.get_children():
                self.tabla.delete(item)
            for llamada in activas + recientes:
                self.tabla.insert("", "end", values=(
                    llamada.get("from", "—"), llamada.get("to", "—"),
                    llamada.get("state", "—"), duracion_llamada(llamada)))
        else:
            self.etiqueta_voip.config(text="AMI: sin datos")

        if eventos:
            for item in self.tabla_hist.get_children():
                self.tabla_hist.delete(item)
            # Los eventos vienen en orden cronológico; se muestran los
            # más recientes primero, hasta 8.
            for evento in reversed(eventos.get("events", [])[-8:]):
                self.tabla_hist.insert("", "end", values=(
                    fmt_hora(evento.get("observed_at")),
                    f"{evento.get('active_members', '—')}/{evento.get('total_members', '—')}",
                    estado_lan(evento)))

        self._job = self.ventana.after(5000, self.actualizar)


if __name__ == "__main__":
    app = ttk.Window(themename="flatly")
    Dashboard(app)
    app.mainloop()
