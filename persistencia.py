"""Lectura actual, estado de la recolección e historial de Po1."""

import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone


def fecha_utc(valor):
    """Devuelve UTC con precisión fija para ordenar fechas en SQLite."""
    if not isinstance(valor, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)",
        valor,
    ):
        raise ValueError("Se requiere fecha ISO 8601 con zona horaria")
    return (
        datetime.fromisoformat(valor)
        .astimezone(timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def lectura_json(fila):
    lectura = dict(fila)
    if lectura["observed_at"].endswith(".000000Z"):
        lectura["observed_at"] = lectura["observed_at"].replace(".000000Z", "Z")
    return lectura


@contextmanager
def conexion(ruta):
    with closing(sqlite3.connect(ruta, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        with db:
            yield db


def inicializar(ruta):
    with conexion(ruta) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS lectura_actual (
                device TEXT NOT NULL,
                interface TEXT NOT NULL,
                active_members INTEGER NOT NULL,
                total_members INTEGER NOT NULL,
                observed_at TEXT NOT NULL,
                stale INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (device, interface)
            );
            CREATE TABLE IF NOT EXISTS eventos (
                id INTEGER PRIMARY KEY,
                device TEXT NOT NULL,
                interface TEXT NOT NULL,
                active_members INTEGER NOT NULL,
                total_members INTEGER NOT NULL,
                observed_at TEXT NOT NULL
            );
        """)


def guardar_lectura(ruta, lectura):
    dispositivo = lectura["device"]
    interfaz = lectura["interface"]
    activos = lectura["active_members"]
    total = lectura["total_members"]
    if (
        (dispositivo, interfaz) != ("S1", "Po1")
        or type(activos) is not int
        or type(total) is not int
        or total != 2
        or not 0 <= activos <= total
    ):
        raise ValueError("Lectura inválida para S1/Po1")
    fecha = fecha_utc(lectura["observed_at"])
    datos = (dispositivo, interfaz, activos, total, fecha)
    with conexion(ruta) as db:
        db.execute("BEGIN IMMEDIATE")
        anterior = db.execute(
            """SELECT active_members, observed_at FROM lectura_actual
               WHERE device = ? AND interface = ?""",
            (dispositivo, interfaz),
        ).fetchone()
        if anterior is not None and fecha < anterior["observed_at"]:
            raise ValueError("La observación es anterior a la lectura guardada")
        if anterior is None or anterior["active_members"] != activos:
            db.execute(
                """INSERT INTO eventos
                   (device, interface, active_members, total_members, observed_at)
                   VALUES (?, ?, ?, ?, ?)""",
                datos,
            )
        db.execute(
            """INSERT INTO lectura_actual
               (device, interface, active_members, total_members, observed_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(device, interface) DO UPDATE SET
                   active_members = excluded.active_members,
                   total_members = excluded.total_members,
                   observed_at = excluded.observed_at,
                   stale = 0""",
            datos,
        )


def registrar_fallo(ruta):
    with conexion(ruta) as db:
        db.execute("UPDATE lectura_actual SET stale = 1 WHERE device = 'S1' AND interface = 'Po1'")


def consultar_lectura(ruta):
    with conexion(ruta) as db:
        fila = db.execute(
            """SELECT device, interface, active_members, total_members, observed_at, stale
               FROM lectura_actual WHERE device = 'S1' AND interface = 'Po1'"""
        ).fetchone()
    return lectura_json(fila) if fila is not None else None


def consultar_eventos(ruta, dispositivo, desde, hasta):
    condiciones = []
    parametros = []
    for condicion, valor in (
        ("device = ?", dispositivo),
        ("observed_at >= ?", desde),
        ("observed_at <= ?", hasta),
    ):
        if valor is not None:
            condiciones.append(condicion)
            parametros.append(valor)
    consulta = "SELECT device, interface, active_members, total_members, observed_at FROM eventos"
    if condiciones:
        consulta += " WHERE " + " AND ".join(condiciones)
    consulta += " ORDER BY observed_at, id"
    with conexion(ruta) as db:
        filas = db.execute(consulta, parametros).fetchall()
    return [lectura_json(fila) for fila in filas]
