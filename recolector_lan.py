import os
import re
import stat
import subprocess
import tempfile
from datetime import datetime, timezone


def consultar_s1_ssh(host, usuario, password, comando="show etherchannel summary", timeout=10):
    """Ejecuta un comando en S1 por SSH usando SSH_ASKPASS sin tocar la terminal."""
    with tempfile.NamedTemporaryFile("w", delete=False, prefix="askpass_") as f:
        f.write("#!/bin/sh\nprintf '%s\\n' \"$SSH_S1_PASS\"\n")
        askpass_path = f.name

    os.chmod(askpass_path, stat.S_IRWXU)

    env = os.environ.copy()
    env["SSH_ASKPASS"] = askpass_path
    env["SSH_ASKPASS_REQUIRE"] = "force"
    env["SSH_S1_PASS"] = password

    cmd = [
        "ssh",
        "-o", "KexAlgorithms=+diffie-hellman-group14-sha1",
        "-o", "Ciphers=+aes256-cbc",
        "-o", "HostKeyAlgorithms=+ssh-rsa",
        "-o", "PubkeyAcceptedAlgorithms=+ssh-rsa",
        "-o", "StrictHostKeyChecking=no",
        "-o", "ConnectTimeout=5",
        f"{usuario}@{host}",
        comando,
    ]

    try:
        resultado = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        raise TimeoutError(f"Tiempo de espera agotado consultando a {host}")
    finally:
        if os.path.exists(askpass_path):
            os.remove(askpass_path)

    if resultado.returncode != 0:
        raise ConnectionError(
            f"Error SSH contra {host} (código {resultado.returncode}): {resultado.stderr.strip()}"
        )

    return resultado.stdout


def interpretar_po1(salida_ssh, interfaz="Po1"):
    """Extrae la línea de Po1 y cuenta cuántos puertos miembros están en estado (P)."""
    patron = rf"^\s*\d+\s+{re.escape(interfaz)}\([^)]+\)(.*)$"
    for linea in salida_ssh.splitlines():
        coincidencia = re.search(patron, linea)
        if coincidencia:
            puertos = coincidencia.group(1)
            return len(re.findall(r"\(P\)", puertos))
    raise ValueError(f"No se encontró la interfaz {interfaz} en la salida de S1")


def obtener_estado_po1(
    host="192.168.90.11",
    usuario="admin",
    password="cisco123",
    device="S1",
    interface="Po1",
    total_members=2,
):
    """Consulta S1 y devuelve el diccionario acordado con el servidor Flask."""
    salida = consultar_s1_ssh(host, usuario, password)
    activos = interpretar_po1(salida, interfaz=interface)
    return {
        "device": device,
        "interface": interface,
        "active_members": activos,
        "total_members": total_members,
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


if __name__ == "__main__":
    import json
    estado = obtener_estado_po1()
    print(json.dumps(estado, indent=2))
