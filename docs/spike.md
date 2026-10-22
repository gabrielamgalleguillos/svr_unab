# Spike técnico (semana 12): plan

**Objetivo:** validar por separado, en localhost, los tres componentes de mayor incertidumbre (riesgo R1) antes de comprometer el Sprint 0. Cierra el **Hito 1**.
**Duración:** 1 semana. **Estado:** plan aprobado el 22-10-2026; en ejecución.

## Prerrequisitos (pasos manuales tuyos)

| # | Paso | Por qué | Estado detectado en tu equipo |
|---|---|---|---|
| 1 | Instalar **Python 3.12** (python.org, casilla «py launcher») | DeepFace/TensorFlow; el stack exige 3.12 | Solo hay Python 3.13 |
| 2 | Instalar **Docker Desktop** (con WSL2) | Evolution API y Mailpit | No instalado |
| 3 | Tener un **número de WhatsApp secundario** en un teléfono | Evolution API se vincula por QR; existe riesgo de bloqueo del número | — |
| 4 | Teléfono **Android** con la app *SMS Gateway for Android* (F-Droid o GitHub) y saldo o plan de SMS | Canal SMS | — |
| 5 | Fotos de prueba **propias o ficticias** (tu cédula y selfies tuyas, o un dataset público como LFW) | Prueba de DeepFace sin datos de terceros | — |

Ni MySQL ni mkcert se necesitan en el spike (son del Sprint 0).

## Estructura

```
spike/
  requirements-spike.txt
  .env.example                # URLs y claves locales de Evolution API y SMS Gateway, sin valores reales
  01_deepface.py
  02_geocerca.py
  03_mensajeria.py
  datos/                      # imágenes de prueba (en .gitignore)
  resultados/                 # CSV y JSON con mediciones (en .gitignore si contienen datos personales)
docker/
  docker-compose.spike.yml    # evolution-api (+ postgres y redis propios de Evolution) y mailpit
```

## Componente 1: biometría con DeepFace (`01_deepface.py`)

Qué probar:
1. `DeepFace.verify(selfie_A, selfie_B)` del mismo rostro y de rostros distintos con **Facenet512** y **ArcFace** (detector `retinaface` y `opencv`).
2. **Selfie contra foto de cédula**, el caso real de OE1 (la foto de la cédula es pequeña, tiene hologramas y reflejos).
3. Anti-spoofing: `DeepFace.extract_faces(selfie, anti_spoofing=True)` con una selfie real y con una **foto de una pantalla** (ataque simple).
4. Tiempo por verificación en CPU (primera carga y en caliente) y uso de RAM.

Punto de diseño a validar: con `verify(..., anti_spoofing=True)` el anti-spoofing se aplica a **ambas** imágenes, y la foto de la cédula es, por definición, «una foto de una foto», así que podría marcarse como spoof. Propuesta: aplicar anti-spoofing **solo a la selfie** con `extract_faces` y luego llamar a `verify` sin anti-spoofing. El spike confirmará este comportamiento.

Criterio de éxito:
- Pares iguales coinciden y pares distintos no, en al menos 9 de 10 pares por modelo.
- La selfie contra la cédula coincide en al menos 4 de 5 casos.
- El ataque con pantalla se detecta en al menos 3 de 5 casos.
- Tiempo en caliente ≤ 5 s por verificación.

Alternativas si falla (código abierto):
- Cambiar de modelo o detector dentro de DeepFace.
- **InsightFace** (`buffalo_l`, ArcFace). Ojo: sus modelos preentrenados tienen licencia **no comercial**, compatible con un proyecto académico; debe quedar documentado.
- Como último recurso, *face_recognition* (dlib), que es menos preciso.

## Componente 2: geocodificación y geocerca (`02_geocerca.py`)

Qué probar:
1. Geocodificar 10 direcciones chilenas ficticias o públicas (por ejemplo, edificios públicos) con Nominatim: `User-Agent` propio con correo de contacto, `countrycodes=cl`, **1 solicitud por segundo** y caché local.
2. Haversine en Python contra la distancia geodésica WGS84 (`geopy.distance.geodesic`) con un error relativo menor a 0,5 % (Haversine usa una Tierra esférica; a 100 m eso equivale a menos de 0,5 m).
3. Clasificación dentro o fuera con radios de 50 y 100 m, usando puntos a 30, 90 y 150 m.
4. Registrar qué direcciones Nominatim no encuentra o ubica con poca precisión (tipo `street` en lugar de `house`), lo que alimenta la historia S1-03 (ajuste manual en el mapa).

Criterio de éxito: al menos 8 de 10 direcciones geocodificadas; Haversine correcto; sin respuestas HTTP 429.
Alternativa: **Photon** (Komoot, basado en OSM) o un Nominatim local en Docker con el extracto de Chile.

Nota: la prueba real de precisión del GPS del celular (R3) requiere HTTPS y se hace en el Sprint 2. En el spike solo se valida el cálculo.

## Componente 3: mensajería (`03_mensajeria.py` + `docker-compose.spike.yml`)

| Canal | Prueba | Éxito | Alternativa si falla |
|---|---|---|---|
| WhatsApp (Evolution API) | Crear instancia, vincular por QR, `sendText` al número personal y consultar estado o webhook de entrega | Mensaje recibido y estado obtenido | WAHA Core (Apache 2.0), también no oficial; o dejar WhatsApp como canal *Could* y priorizar SMS y correo |
| SMS (SMS Gateway for Android, modo local) | `POST /message` a la IP del teléfono en la LAN; consultar estado | SMS recibido; estado `Delivered` | Modo nube gratuito de la misma app; o *Gammu* con un módem USB |
| Correo (Mailpit) | `smtplib` hacia `localhost:1025` | Visible en `localhost:8025` | — (Mailpit es estable) |

El script del spike ya usará una interfaz mínima `CanalNotificacion.enviar(destino, mensaje) -> ResultadoEnvio` para validar el diseño de proveedores intercambiables.

## Cómo ejecutarlo

```powershell
# Desde C:\xampp\htdocs_tesis
py -3.12 -m venv .venv-spike
.venv-spike\Scripts\python.exe -m pip install -r spike\requirements-spike.txt
copy spike\.env.example spike\.env      # y completar

cd spike
..\.venv-spike\Scripts\python.exe 02_geocerca.py
..\.venv-spike\Scripts\python.exe 01_deepface.py          # requiere spike\datos\pares.csv y antispoofing.csv

cd ..
docker compose --env-file spike/.env -f docker/docker-compose.spike.yml up -d
cd spike
..\.venv-spike\Scripts\python.exe 03_mensajeria.py qr     # escanear resultados\qr.png con el número secundario
..\.venv-spike\Scripts\python.exe 03_mensajeria.py enviar
..\.venv-spike\Scripts\python.exe 03_mensajeria.py respaldo
```

Formato de `spike\datos\pares.csv` (las imágenes van en la misma carpeta, que está en `.gitignore`):

```
imagen_a,imagen_b,misma_persona,caso
selfie1.jpg,selfie2.jpg,1,selfie-selfie
selfie1.jpg,otra_persona.jpg,0,selfie-selfie
selfie1.jpg,cedula.jpg,1,selfie-cedula
```

Formato de `spike\datos\antispoofing.csv`: `imagen,real` (1 = selfie tomada en vivo; 0 = foto de una pantalla o de una impresión).

## Resultados

| Componente | Prueba | Resultado | Decisión |
|---|---|---|---|
| Geocerca | Haversine vs. geodésica WGS84 (30, 90, 150 y 1000 m; 4 rumbos) | Error máximo 0,255 % (0,38 m a 150 m). Clasificación con radios de 50 y 100 m correcta en 16/16 puntos | **Seguir** |
| Geocerca | Nominatim, 10 direcciones, 1 req/s | 10/10 geocodificadas, 0 respuestas 429, 21 s en total. 7/10 con número de casa; 2 resueltas solo a la calle (Av. República 252, Av. Brasil 2950) y 1 solo al barrio (Los Leones 567) | **Seguir, con ajuste:** 3 de cada 10 direcciones quedan lejos del domicilio real, así que el ajuste manual del punto en el mapa (S1-03) pasa de *Should* a ***Must***. Se guarda la precisión de la geocodificación en `Domicilio` |
| Biometría | DeepFace: pares, selfie vs. cédula, anti-spoofing, DT-10, tiempos | Pendiente: requiere Python 3.12 e imágenes de prueba | — |
| Mensajería | WhatsApp (Evolution API), SMS (Android), correo (Mailpit), cadena de respaldo | Pendiente: requiere Docker Desktop, número secundario y teléfono Android. Ya se comprobó que un canal caído devuelve `FALLIDO` sin cortar la ejecución | — |

Ambiente de la ejecución de la geocerca: Windows 11, Python 3.13 (las dependencias de esa prueba no dependen de la versión), geopy 2.5.0, requests 2.34.2, 22-10-2026.

## Entregable

`docs/spike.md` (este archivo) se completa con una tabla de **resultados**: componente, prueba, resultado, tiempo y decisión (seguir, ajustar o cambiar). Si un componente falla, me detengo y propongo la alternativa antes del Sprint 0, como pide el riesgo R1.
