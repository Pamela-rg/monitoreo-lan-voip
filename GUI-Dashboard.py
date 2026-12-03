import json
import urllib.request
from datetime import datetime, timezone

import ttkbootstrap as ttk

# Dirección del backend
URL_BACKEND = "http://127.0.0.1:5000"



def ahora():
    """Fecha y hora actual en formato ISO, como la usa el equipo."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def estado_lan(datos):
    """Regresa 'ok', 'degradado' o 'sin datos' según el JSON de LAN."""
    if datos["status"] != "up":
        return "sin datos"
    if datos["active_members"] < datos["total_members"]:
        return "degradado"
    return "ok"


COLORES = {"ok": "#15803d", "degradado": "#b45309", "sin datos": "#64748b"}


class Dashboard:
    def __init__(self, ventana):
        self.ventana = ventana
        self.ventana.title("Monitoreo LAN y VoIP")
        self.ventana.geometry("900x600")

        # --- Botón Conectar: reintenta la conexión al backend del código ---
        fila = ttk.Frame(ventana, padding=10)
        fila.pack(fill="x")
        ttk.Button(fila, text="Conectar",
                   command=self.conectar).pack(side="left", padx=3)
        ttk.Label(fila, text="Conecta al backend definido en el código.").pack(side="left")

        # --- Panel LAN ---
        lan = ttk.Labelframe(ventana, text="LAN — EtherChannel Po1", padding=12)
        lan.pack(fill="x", padx=10, pady=5)
        self.etiqueta_lan = ttk.Label(lan, text="", font=("", 13, "bold"))
        self.etiqueta_lan.pack(anchor="w")
        self.texto_lan = ttk.Label(lan, text="")
        self.texto_lan.pack(anchor="w")

        # --- Panel VoIP ---
        voip = ttk.Labelframe(ventana, text="VoIP — Asterisk", padding=12)
        voip.pack(fill="both", expand=True, padx=10, pady=5)
        self.etiqueta_voip = ttk.Label(voip, text="", font=("", 13, "bold"))
        self.etiqueta_voip.pack(anchor="w")
        self.tabla = ttk.Treeview(voip, columns=("origen", "destino", "estado", "duracion"),
                                  show="headings", height=6)
        for col, titulo in [("origen", "Origen"), ("destino", "Destino"),
                            ("estado", "Estado"), ("duracion", "Duración (s)")]:
            self.tabla.heading(col, text=titulo)
        self.tabla.pack(fill="both", expand=True)

        self.aviso = ttk.Label(ventana, text="", padding=10)
        self.aviso.pack(fill="x")
        self.actualizar()  # primera actualización al abrir

    def conectar(self):
        """Botón Conectar: (re)conecta al backend fijo del código."""
        self.actualizar()

    def leer(self, ruta):
        """Lee un JSON del backend real. Si algo falla, regresa None."""
        try:
            with urllib.request.urlopen(URL_BACKEND + ruta, timeout=3) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

    def actualizar(self):
        """Actualiza los dos paneles y se vuelve a llamar en 5 segundos."""
        lan = self.leer("/api/lan")
        voip = self.leer("/api/voip")
        self.aviso.config(text="" if lan and voip else
                          "No se pudo conectar al backend. "
                          "Revisa que esté corriendo y que la dirección del código sea la correcta.")

        if lan:
            estado = estado_lan(lan)
            self.etiqueta_lan.config(text=f"Po1: {estado}  "
                f"{lan['active_members']}/{lan['total_members']} miembros",
                foreground="white", background=COLORES[estado])
            miembros = ["Et0/1: activo (P)" if lan["active_members"] >= 1 else "Et0/1: inactivo",
                        "Et0/2: activo (P)" if lan["active_members"] >= 2 else "Et0/2: inactivo"]
            self.texto_lan.config(text=f"{lan['device']} — {lan['interface']} | "
                + " | ".join(miembros) + f" | Observado: {lan['observed_at']}")
        else:
            self.etiqueta_lan.config(text="Po1: sin datos", foreground="white",
                                     background=COLORES["sin datos"])
            self.texto_lan.config(text="Sin datos de LAN.")
        if voip:
            ami = "conectado" if voip["ami_connected"] else "sin conexión"
            self.etiqueta_voip.config(text=f"AMI: {ami} — "
                f"{voip['active_calls_count']} llamada(s) activa(s)")
            for item in self.tabla.get_children():
                self.tabla.delete(item)
            for llamada in voip["active_calls"] + voip["recent_calls"]:
                self.tabla.insert("", "end", values=(
                    llamada["from"], llamada["to"], llamada["state"],
                    llamada["duration_sec"]))
        else:
            self.etiqueta_voip.config(text="AMI: sin datos")

        self.ventana.after(5000, self.actualizar)


if __name__ == "__main__":
    app = ttk.Window(themename="flatly")
    Dashboard(app)
    app.mainloop()
