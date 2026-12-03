# Monitoreo LAN y VoIP

Proyecto integrador de Programación en Red del Equipo 4. Permite observar el enlace agregado EtherChannel `Po1` del switch S1 y las llamadas de una central Asterisk en un laboratorio de GNS3. Durante una llamada entre las extensiones 1001 y 1002, por ejemplo, se puede consultar si el enlace pasó de dos miembros activos a uno y comprobar si la llamada continúa activa.

## Cómo funciona

- **Red LAN.** `recolector_lan.py` se conecta por SSH a S1, ejecuta `show etherchannel summary` y cuenta los miembros de Po1 marcados con `(P)`. El servidor toma una muestra cada diez segundos por defecto.
- **Telefonía.** `recolector_voip.py` escucha eventos de Asterisk Manager Interface (AMI) por TCP en un hilo. Agrupa los canales por `Linkedid` y mantiene en memoria las llamadas en curso y hasta veinte llamadas finalizadas. Este historial se reinicia al detener el proceso.
- **Servidor.** `servidor.py` publica los datos por HTTP en formato JSON. Para la LAN, `persistencia.py` guarda en SQLite la última lectura válida, la primera observación y cada cambio de conteo. Tres lecturas sucesivas de 2/2, 2/2 y 1/2 producen dos entradas en el historial.
- **Cliente.** `GUI-Dashboard.py` es la ventana de escritorio en ttkbootstrap para consultar Po1 y las llamadas. La API también se puede consultar con curl.

## Probar la API sin GNS3

Desde la raíz del repositorio, con Python 3.11 o posterior:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install Flask
python servidor.py
```

En el primer arranque con la base de simulación vacía, el servidor guarda una muestra de S1 con 2/2 miembros activos. El modo de prueba usa `simulacion.sqlite3`. Desde otra terminal:

```bash
curl -sS http://127.0.0.1:5000/api/v1/status
curl -sS 'http://127.0.0.1:5000/api/v1/events?device=S1'
curl -sS http://127.0.0.1:5000/api/v1/calls
```

| Ruta GET | Resultado |
| --- | --- |
| `/api/v1/status` | Dispositivo, interfaz, miembros activos y totales, estado y hora UTC de la muestra. |
| `/api/v1/events` | Lista `events` de cambios LAN, en orden cronológico. Admite `device`, `from` y `to`. Las fechas usan ISO 8601 con zona horaria y los límites son inclusivos. |
| `/api/v1/calls` | Estado de conexión AMI, conteo y listas de llamadas activas y recientes. Con VoIP desactivado devuelve `ami_connected: false` y listas vacías. |

Para Po1, `up` significa 2/2, `degraded` significa 1/2 y `down` significa 0/2. Si falla la recolección después de una lectura válida, `stale` conserva el conteo y la hora de esa lectura. Si aún no se ha obtenido una lectura válida, el estado es `unknown`.

## Arrancar con el laboratorio

El equipo que ejecuta Flask necesita el cliente OpenSSH, acceso SSH de lectura a S1 y una cuenta AMI en Asterisk con acceso a los eventos de llamada. Comprueba que el destino y el usuario del recolector LAN corresponden a tu laboratorio. En el escenario original, S1 usa `192.168.90.11` y el servidor de telefonía usa `192.168.40.2`.

Con Flask en la misma máquina que Asterisk, activa el entorno virtual y ejecuta en Bash:

```bash
read -rsp 'Contraseña AMI: ' AMI_PASSWORD
echo
export AMI_PASSWORD
python servidor.py --host 192.168.40.2 --recolector recolector_lan:obtener_estado_po1 --voip
```

Ajusta `--host` a una dirección asignada a la máquina de Flask y alcanzable desde el cliente. AMI usa por defecto `127.0.0.1:5038` y el usuario `monitor`. Puedes ajustar `AMI_HOST` y `AMI_USER` antes de arrancar. El modo con recolector LAN usa `laboratorio.sqlite3`. Consulta `python servidor.py --help` para cambiar la base, el puerto o el intervalo.

## Cliente gráfico y estado de integración

El cliente requiere Tk y ttkbootstrap. En Debian, Tk está disponible en el paquete `python3-tk`. Con el entorno virtual activo, instala ttkbootstrap con `python -m pip install ttkbootstrap` y abre la ventana con `python GUI-Dashboard.py`.

La versión actual de la ventana consulta `/api/lan` y `/api/voip` en localhost. Falta alinearla con `/api/v1/status` y `/api/v1/calls`, interpretar los estados LAN y admitir llamadas activas cuya duración aún no está disponible. Mientras se completa esa integración, utiliza las rutas de la API para comprobar el funcionamiento del servidor. La validación de extremo a extremo con S1 y una llamada real en GNS3 queda pendiente.
