# QA-02: prueba de carga del pico de verificación

- **Fecha:** 07-12-2026, etapa de calidad.
- **Herramienta:** k6 v1.8.3 (Grafana Labs), gratuita y local. Se descargó desde la página oficial y se verificó con su suma SHA-256 publicada.
- **Criterio de aceptación (backlog):** pico de 20 usuarios simultáneos, con margen ×5; p95 y tasa de error documentados.
- **Resultado:** **aceptado.** Con la corrección C1 no hubo ningún error en 3.000 solicitudes, ni con 20 ni con 100 personas a la vez. Los tiempos de respuesta están en la sección 3.

## 1. Qué se midió

Cada usuario virtual es una persona que verifica, igual que en el celular:

1. abre el enlace;
2. ingresa su RUN;
3. comparte su ubicación;
4. sube una selfie de 360 KB;
5. consulta el estado.

Entre pasos espera 1 a 2 segundos. Cada verificación usa un enlace distinto, porque son de un solo uso.

| Escenario | Personas a la vez | Verificaciones | Solicitudes |
|---|---|---|---|
| Pico del piloto | 20 | 100 (5 cada una) | 500 |
| Margen ×5 | 100 | 500 (5 cada una) | 2.500 |

Todas las personas parten en el **mismo segundo**. Es el peor caso: en la práctica los avisos llegan a las 22:00, pero cada persona abre el enlace cuando lo ve, dentro de una ventana de 2 horas.

### Ambiente

- **Equipo:** el mismo del piloto (Windows 11, 8 núcleos). k6 corrió en el mismo equipo, así que también consumió CPU.
- **Servidor:** `runserver`, el mismo que usa el piloto detrás del túnel, con `DEBUG=False`, en el puerto 8001.
- **Datos:** se usó la base `test_svr_db`, con 700 personas y enlaces **ficticios** creados por `scripts/carga/preparar_datos.py`. La base del sistema (`svr_db`) no se tocó. Al terminar se eliminaron la base de prueba y las imágenes ficticias.
- **Comparación facial:** no se incluye en la medición. Se ejecuta en segundo plano (django-q2), después de que la persona recibe «Proceso completado»; su tiempo está en la sección 4.
- **Túnel:** no se midió. La prueba fue local, para medir al servidor y no a la conexión a internet.

## 2. Hallazgo y corrección

| # | Hallazgo | Corrección |
|---|---|---|
| C1 | En la primera corrida con 20 personas, **9 de 100 verificaciones fallaron** (9 %): el equipo rechazó la conexión («el equipo de destino denegó expresamente dicha conexión»). El servidor de Django deja solo **10 conexiones en espera**; las que llegan juntas por sobre ese número se rechazan | Se amplió la cola a 128 conexiones (`apps/core/apps.py`). Con el mismo escenario: 0 % de errores |

## 3. Resultados (con la corrección C1)

| Escenario | Errores | Mediana | p95 | Máximo | Verificaciones completas por segundo |
|---|---|---|---|---|---|
| 20 a la vez | **0 %** (0 de 500) | 0,89 s | **4,03 s** | 4,92 s | 1,64 |
| 100 a la vez (×5) | **0 %** (0 de 2.500) | 9,19 s | **16,33 s** | 22,68 s | 1,86 |

### p95 por paso

| Paso | 20 a la vez | 100 a la vez |
|---|---|---|
| 1. Abrir el enlace | 1,69 s | 15,21 s |
| 2. RUN | 4,87 s | 18,68 s |
| 3. Ubicación | 1,02 s | 11,18 s |
| 4. Selfie (subida, reducción y cifrado) | 4,06 s | 14,09 s |
| 5. Estado | 1,11 s | 12,73 s |

### Lectura

- **Ninguna solicitud falló**, ni con 100 personas en el mismo segundo.
- **El servidor procesa unas 1,6 a 1,9 verificaciones completas por segundo.** Con 20 personas a la vez, todas terminan en menos de 17 segundos. Con 100, en poco más de un minuto. Ambos tiempos están muy por debajo de la ventana de 2 horas.
- **Las esperas crecen con la simultaneidad.** `runserver` es un solo proceso de Python, y los pasos con más cálculo (la selfie y el RUN, que también encola tareas) se ponen en fila. Con 20 personas, el p95 de 4 segundos es aceptable para el piloto: la pantalla muestra «procesando» mientras espera. Con 100, la espera de hasta 20 segundos por paso es incómoda, pero el proceso se completa.
- **El piloto tiene 5 usuarios**, una cuarta parte del pico medido.

## 4. Comparación facial en segundo plano

En la prueba con un celular real (29-11-2026), DeepFace tardó **4,1 s** y **2,3 s** por comparación; la primera incluye la carga del modelo. Con los 2 procesos de la cola, eso da unas 50 comparaciones por minuto: 20 verificaciones simultáneas quedan clasificadas en menos de 30 segundos y 100 en unos 2 minutos. No afecta a la persona, que ya recibió «Proceso completado».

## 5. Recomendaciones para una puesta en marcha

- **Servidor de aplicación:** reemplazar `runserver` por un servidor de producción con varios procesos (por ejemplo, waitress en Windows o gunicorn en Linux).
- **Cola de tareas:** aumentar los procesos de la cola según el número de personas.
- **Precarga del modelo:** encolar la precarga del modelo facial una sola vez, no en cada RUN correcto. Es una observación menor: hoy cada verificación encola 2 tareas de precarga, que son rápidas una vez cargado el modelo.

## 6. Cómo repetir la prueba

```powershell
# 1. Base de prueba con datos ficticios (solo test_svr_db)
$env:DB_NAME="test_svr_db"; .venv\Scripts\python.exe manage.py migrate
$env:SVR_CARGA_N="700"; $env:SVR_CARGA_SALIDA="C:\ruta\tokens.json"
.venv\Scripts\python.exe manage.py shell -c "exec(open('scripts/carga/preparar_datos.py', encoding='utf-8').read())"
# 2. Servidor de prueba en el puerto 8001 (otra ventana, con DB_NAME=test_svr_db y DEBUG=False)
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8001 --noreload --insecure
# 3. Escenarios
k6 run -e TOKENS=C:\ruta\tokens.json -e SELFIE=C:\ruta\selfie.jpg -e VUS=20 -e OFFSET=0 scripts\carga\verificacion.js
k6 run -e TOKENS=C:\ruta\tokens.json -e SELFIE=C:\ruta\selfie.jpg -e VUS=100 -e OFFSET=100 scripts\carga\verificacion.js
```

Los resúmenes de k6 de esta medición (`resumen_20.json` y `resumen_100.json`) quedaron en `herramientas\k6\datos`, fuera del repositorio.
