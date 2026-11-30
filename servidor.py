"""API inicial de telemetría con una lectura simulada de Po1."""

from flask import Flask, jsonify

app = Flask(__name__)

ESTADO_PRUEBA = {
    "device": "S1",
    "interface": "Po1",
    "active_members": 2,
    "total_members": 2,
    "observed_at": "2026-11-30T02:00:00Z",
}


def calcular_estado(active_members, total_members):
    if active_members == total_members:
        return "up"
    if active_members == 0:
        return "down"
    return "degraded"


@app.get("/api/v1/status")
def obtener_estado():
    return jsonify(
        **ESTADO_PRUEBA,
        status=calcular_estado(
            ESTADO_PRUEBA["active_members"], ESTADO_PRUEBA["total_members"]
        ),
    )
