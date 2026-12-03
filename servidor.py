"""API Flask de telemetría LAN y VoIP."""

import argparse
import logging
import os
from importlib import import_module
from pathlib import Path
from threading import Event, Thread

from flask import Flask, jsonify, request

from persistencia import (
    consultar_eventos,
    consultar_lectura,
    fecha_utc,
    guardar_lectura,
    inicializar,
    registrar_fallo,
)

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


def recolectar_una_vez(ruta, recolector):
    try:
        lectura = recolector()
    except Exception as error:
        registrar_fallo(ruta)
        logging.warning("Falló el recolector (%s)", type(error).__name__)
        return
    try:
        guardar_lectura(ruta, lectura)
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        registrar_fallo(ruta)
        logging.warning("Lectura rechazada (%s)", type(error).__name__)


def crear_app(ruta, voip=None):
    app = Flask(__name__)
    inicializar(ruta)

    @app.get("/api/v1/calls")
    def obtener_llamadas():
        if voip is None:
            return jsonify(service="asterisk", ami_connected=False,
                           active_calls_count=0, active_calls=[], recent_calls=[],
                           observed_at=None)
        return jsonify(voip.obtener_estado_voip())

    @app.get("/api/v1/status")
    def obtener_estado():
        lectura = consultar_lectura(ruta)
        if lectura is None:
            lectura = {
                "device": "S1",
                "interface": "Po1",
                "active_members": None,
                "total_members": 2,
                "status": "unknown",
                "observed_at": None,
            }
        elif lectura.pop("stale"):
            lectura["status"] = "stale"
        else:
            lectura["status"] = calcular_estado(
                lectura["active_members"], lectura["total_members"]
            )
        return jsonify(lectura)

    @app.get("/api/v1/events")
    def obtener_eventos():
        dispositivo = request.args.get("device")
        fechas = {}
        for filtro in ("from", "to"):
            valor = request.args.get(filtro)
            try:
                fechas[filtro] = None if valor is None else fecha_utc(valor)
            except (ValueError, OverflowError):
                return jsonify(error=f"Fecha inválida en {filtro}. Use ISO 8601 con zona horaria."), 400

        desde, hasta = fechas["from"], fechas["to"]
        if desde is not None and hasta is not None and desde > hasta:
            return jsonify(error="from debe ser anterior o igual a to."), 400
        eventos = consultar_eventos(ruta, dispositivo, desde, hasta)
        for evento in eventos:
            evento["status"] = calcular_estado(evento["active_members"], evento["total_members"])
        return jsonify({"events": eventos})

    return app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--recolector", metavar="MODULO:FUNCION")
    parser.add_argument("--intervalo", type=int, default=10)
    parser.add_argument("--voip", action="store_true",
                        help="Conectar a Asterisk con AMI_PASSWORD y opcionalmente AMI_HOST y AMI_USER")
    args = parser.parse_args()
    if args.intervalo < 1:
        parser.error("--intervalo debe ser de al menos un segundo")

    nombre_db = "laboratorio.sqlite3" if args.recolector else "simulacion.sqlite3"
    ruta = args.db or Path(__file__).with_name(nombre_db)
    voip = None
    if args.voip:
        password = os.getenv("AMI_PASSWORD")
        if not password:
            parser.error("--voip requiere la variable AMI_PASSWORD")
        from recolector_voip import RecolectorVoIP
        voip = RecolectorVoIP(host=os.getenv("AMI_HOST", "127.0.0.1"),
                              usuario=os.getenv("AMI_USER", "monitor"), password=password)

    app = crear_app(ruta, voip)
    detener = Event()

    def recolectar_periodicamente():
        while not detener.is_set():
            recolectar_una_vez(ruta, recolector)
            detener.wait(args.intervalo)

    if args.recolector:
        modulo, separador, funcion = args.recolector.partition(":")
        if not separador or not modulo or not funcion:
            parser.error("--recolector debe tener el formato MODULO:FUNCION")
        recolector = getattr(import_module(modulo), funcion)
        if not callable(recolector):
            parser.error("--recolector debe referirse a una función")
        Thread(target=recolectar_periodicamente, daemon=True).start()
    elif consultar_lectura(ruta) is None:
        guardar_lectura(ruta, ESTADO_PRUEBA)

    try:
        if voip is not None:
            voip.iniciar()
        app.run(host=args.host, port=args.port, threaded=True)
    finally:
        detener.set()
        if voip is not None:
            voip.detener()


if __name__ == "__main__":
    main()
