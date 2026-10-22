# Product Backlog inicial: SVR

**Proyecto:** Sistema de Verificación Remota de Cumplimiento de Penas Sustitutivas (SVR)
**Product Owner / Scrum Master / Equipo:** Gabriela Galleguillos Angulo
**Fuente de requisitos:** informe del proyecto (versión «rev jp», 22-10-2026)
**Estado:** aprobado el 22-10-2026.

Priorización MoSCoW: **M** = Must (sin esto no se cumple el OE), **S** = Should (importante, recortable si hay atraso; ver R9), **C** = Could (si sobra tiempo), **W** = Won't (fuera del alcance de esta versión).

Formato de historia: *Como <rol>, quiero <acción>, para <beneficio>.* Los criterios de aceptación (CA) completos se detallan en el Sprint Planning de cada sprint (`docs/sprint-N.md`); aquí van los esenciales.

Roles: **AC** = administrador de casos (Gendarmería), **FC** = funcionario de Carabineros, **PC** = persona controlada (sin cuenta, accede por enlace), **DEV** = desarrolladora.

---

## Spike técnico (semana 12): validar riesgo R1

| ID | Historia | MoSCoW | CA esenciales |
|---|---|---|---|
| SP-01 | Como DEV, quiero comparar dos imágenes con `DeepFace.verify` (Facenet512 y ArcFace), para saber si la biometría local es viable. | M | Pares mismo/distinto rostro dan resultados correctos; se mide el tiempo por verificación en CPU; anti-spoofing ejecuta sobre la selfie. |
| SP-02 | Como DEV, quiero geocodificar direcciones chilenas con Nominatim y calcular Haversine, para validar la geocerca. | M | 10 direcciones de prueba geocodificadas respetando 1 req/s y con User-Agent propio; distancia comparada con una referencia conocida (error < 1 m). |
| SP-03 | Como DEV, quiero enviar un WhatsApp por Evolution API, un SMS por SMS Gateway for Android y un correo a Mailpit, para validar los tres canales. | M | Un mensaje recibido por canal; se obtiene el estado de entrega o, al menos, el ID del mensaje. |
| SP-04 | Como DEV, quiero un informe del spike con resultados y decisión por componente, para cerrar el Hito 1. | M | `docs/spike.md` con tabla de resultados, tiempos y alternativa propuesta si algo falló. |

## Sprint 0 (semana 14): ambiente base

| ID | Historia | MoSCoW | CA esenciales |
|---|---|---|---|
| S0-01 | Como DEV, quiero un proyecto Django con settings por ambiente (`base`, `local`, `piloto`) y secretos en `.env`, para no tener credenciales en el código. | M | `.env.example` sin valores reales; `manage.py check --deploy` sin errores críticos en `piloto`. |
| S0-02 | Como DEV, quiero MySQL 8 con `utf8mb4` y zona horaria `America/Santiago`, para cumplir la Tabla de herramientas. | M | Migraciones aplican desde cero. |
| S0-03 | Como DEV, quiero un `docker-compose` con Evolution API y Mailpit, para levantar los servicios de mensajería con un comando. | M | `docker compose up -d` levanta ambos; Mailpit visible en `localhost:8025`. |
| S0-04 | Como DEV, quiero HTTPS local con mkcert y `runserver_plus`, para que cámara y GPS funcionen en el celular. | M | El celular en la misma red abre el sitio sin advertencia tras instalar la CA local. |
| S0-05 | Como DEV, quiero los modelos y migraciones del modelo de datos aprobado, para construir sobre una base estable. | M | Todas las entidades de `docs/modelo-datos.md` creadas; admin de Django registrado. |
| S0-06 | Como DEV, quiero roles (grupos) AC y FC con permisos, para aplicar control de acceso por rol desde el inicio. | M | Comando `crear_roles` idempotente; pruebas de que FC no accede a vistas de AC y viceversa. |
| S0-07 | Como DEV, quiero un registro de accesos (usuario o token, IP, dispositivo, navegador), para la evidencia del flujo «Acceso general». | M | Middleware que registra cada solicitud a vistas del SVR. |
| S0-08 | Como DEV, quiero un `README` de instalación en Windows, para que el ambiente se levante desde cero. | M | Una persona sigue el README en un equipo limpio y llega a la pantalla de login. |
| S0-09 | Como DEV, quiero utilidades probadas de RUT (módulo 11) y cifrado Fernet, para reutilizarlas en todos los módulos. | M | Pruebas unitarias con RUT válidos, inválidos y con `K`; cifrar/descifrar ida y vuelta. |

## Sprint 1 (semanas 15–16): OE1, enrolamiento e identificación biométrica

Métrica: enrolamiento ≤ 5 min; verificación exitosa ≥ 95 %.

| ID | Historia | MoSCoW | CA esenciales |
|---|---|---|---|
| S1-01 | Como AC, quiero dar de alta a una persona controlada con RUT, nombre, contacto, dirección, tipo de pena y horario de control, para incorporarla al sistema. | M | RUT validado con DV; dirección geocodificada una sola vez; queda registrado quién y cuándo. |
| S1-02 | Como AC, quiero cargar personas por CSV con geocodificación, para dar de alta varios casos a la vez. | M | Respeta 1 req/s; informe de filas aceptadas y rechazadas con el motivo; no duplica RUT. |
| S1-03 | Como AC, quiero ajustar en un mapa Leaflet el punto del domicilio y el radio (50–100 m), para corregir geocodificaciones imprecisas. | S | El radio fuera de rango se rechaza; el cambio queda auditado. |
| S1-04 | Como AC, quiero dar de baja a una persona (baja lógica), para que deje de recibir controles sin perder la evidencia. | M | No se generan tokens para personas dadas de baja; queda registrado quién y cuándo. |
| S1-05 | Como PC, quiero enrolarme desde un enlace con foto de mi cédula y una selfie guiada, sin instalar nada, para quedar habilitado. | M | Funciona en Chrome Android y Safari iOS; face-api guía la captura (rostro centrado, parpadeo o giro). |
| S1-06 | Como sistema, quiero comparar 1:1 la selfie con la foto de la cédula en el servidor (DeepFace) con anti-spoofing sobre la selfie, para evitar la suplantación. | M | El navegador nunca envía el resultado; se registran puntaje, umbral, modelo, anti-spoofing y hora. |
| S1-07 | Como sistema, quiero guardar las imágenes cifradas con Fernet en disco y solo la ruta en la BD, para proteger datos sensibles. | M | El archivo en disco no es una imagen legible; la BD no contiene base64. |
| S1-08 | Como AC, quiero ver las imágenes de un enrolamiento solo si tengo permiso, y que cada acceso quede auditado, para cumplir la Ley 21.719. | M | FC sin permiso recibe 403; cada visualización crea un registro de auditoría. |
| S1-09 | Como PC, quiero aceptar un consentimiento informado antes de capturar mi rostro, para saber qué datos se tratan y por qué. | M | Sin aceptación no se activa la cámara; se guarda versión del texto y fecha. |
| S1-10 | Como sistema, quiero medir la duración de cada enrolamiento, para calcular la métrica de OE1. | M | Inicio y fin registrados; promedio visible en el admin. |
| S1-11 | Como AC, quiero revisar manualmente los enrolamientos fallidos, para aprobar o rechazar casos dudosos. | S | Decisión y responsable registrados. |

## Sprint 2 (semanas 17–18): OE2, verificación de ubicación y notificación

Métrica: ubicación válida ≥ 98 %; notificación entregada por algún canal ≥ 99 %.

| ID | Historia | MoSCoW | CA esenciales |
|---|---|---|---|
| S2-01 | Como sistema, quiero generar tokens de un solo uso que expiran en 2 h (individual, masivo, diario programado y aleatorio), para crear cada instancia de control. | M | En la BD se guarda solo el hash del token; tarea diaria en django-q2 dentro del horario de cada persona. |
| S2-02 | Como PC, quiero abrir `verificar/<token>` e ingresar mi RUT, para iniciar la verificación. | M | Valida DV; tras 3 intentos fallidos el token se bloquea 15 min. |
| S2-03 | Como PC, quiero compartir mi ubicación, para acreditar que estoy en mi domicilio. | M | Se envían lat, lon y precisión; el servidor calcula Haversine; precisión baja genera `ALERTA_BAJA_CONFIANZA`. |
| S2-04 | Como PC, quiero verificar mi rostro (1 reintento inmediato), para acreditar mi identidad. | M | Comparación en servidor contra la referencia del enrolamiento; tras 2 fallos el caso pasa a revisión manual. |
| S2-05 | Como PC, quiero ver solo «Proceso completado», para no conocer el detalle del resultado. | M | Ninguna respuesta HTTP al navegador incluye el resultado ni la distancia. |
| S2-06 | Como sistema, quiero registrar `ALERTA_SEGURIDAD` si alguien reutiliza un token, y reenviar uno nuevo si un token expira sin uso, para mitigar R11. | M | Pruebas para token usado, expirado y bloqueado. |
| S2-07 | Como sistema, quiero enviar el enlace por WhatsApp → SMS → correo con reintento, mediante la interfaz `CanalNotificacion`, para asegurar la entrega. | M | Si un canal falla, pasa al siguiente; cada intento queda en la bitácora con canal, estado, intento y hora. |
| S2-08 | Como FC, quiero lanzar notificaciones a todos o a una muestra aleatoria, para hacer verificaciones sorpresa. | M | Tamaño de muestra configurable; la selección queda registrada. |
| S2-09 | Como sistema, quiero aplicar la ventana de tolerancia de 30 min con reintento automático, para no penalizar fallas transitorias. | M | Reenvío automático dentro de la ventana; al vencer, `ALERTA_TIEMPO`. |
| S2-10 | Como DEV, quiero ver la bitácora de envíos en el admin y la tasa de entrega, para medir OE2. | S | Tasa = instancias con al menos un envío entregado / instancias notificadas. |

## Sprint 3 (semanas 19–20): OE3, panel de priorización

Métrica: reducción de visitas presenciales a cumplidores ≥ 40 %.

| ID | Historia | MoSCoW | CA esenciales |
|---|---|---|---|
| S3-01 | Como sistema, quiero un motor de reglas que clasifique cada instancia y guarde la regla aplicada, para justificar cada prioridad. | M | Reglas de horario, geocerca, biometría, precisión, expiración y seguridad; código de regla y versión guardados. |
| S3-02 | Como FC, quiero un listado priorizado (alta, media, baja) filtrable por fecha y comuna, para planificar visitas. | M | Orden según las reglas del informe; vista solo para FC. |
| S3-03 | Como FC, quiero ver en un mapa Leaflet los domicilios y la última ubicación reportada, para organizar la ruta. | M | Marcadores coloreados por prioridad; geocerca dibujada. |
| S3-04 | Como FC, quiero registrar el resultado de una visita presencial, para dejar evidencia. | M | Funcionario, fecha y resultado registrados; FC no puede editar visitas de otro. |
| S3-05 | Como FC, quiero indicadores y gráficos (Chart.js) de cumplimiento y alertas, para tener una visión general. | M | Indicador de reducción de visitas a cumplidores con su fórmula documentada. |
| S3-06 | Como FC, quiero resolver los casos en revisión manual, para cerrar los falsos negativos biométricos (R2). | S | Decisión y responsable registrados; la reclasificación conserva la regla original. |
| S3-07 | Como FC, quiero exportar el listado priorizado a CSV o Excel, para usarlo sin conexión. | C | La exportación queda auditada. |

## Monitoreo y control / QA (semanas 21–22)

| ID | Historia | MoSCoW | CA esenciales |
|---|---|---|---|
| QA-01 | Pruebas de integración de los flujos completos (con mocks de DeepFace, Nominatim y canales). | M | Cobertura de los cinco flujos. |
| QA-02 | Prueba de carga con k6 del pico de verificación (20 usuarios simultáneos, con margen ×5). | M | p95 y tasa de error documentados. |
| QA-03 | Revisión de seguridad: roles, tokens, OWASP Top 10, cabeceras, CSRF, rate limiting. | M | Checklist en `docs/qa-seguridad.md`; sin hallazgos críticos abiertos. |
| QA-04 | Pruebas de usabilidad del enrolamiento con 3–5 personas. | S | Tiempo medido y hallazgos corregidos. |
| QA-05 | Respaldo y restauración con `mysqldump` (archivos cifrados incluidos). | M | Restauración probada en una BD vacía. |
| QA-06 | Checklist DPIA (Ley 21.719) actualizado. | M | Documento en `docs/`. |

## Piloto (semanas 23–24): OE4

| ID | Historia | MoSCoW | CA esenciales |
|---|---|---|---|
| P-01 | Guía para exponer el sitio con `cloudflared` y actualizar `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS`. | M | Paso a paso en el README. |
| P-02 | Monitor de disponibilidad (chequeo periódico de `/salud/` con django-q2). | M | Disponibilidad = chequeos OK / chequeos totales. |
| P-03 | Tablero de métricas OE1–OE4 con exportación. | M | Cada métrica muestra fórmula, valor y meta. |
| P-04 | Enrolar a 20 usuarios amistosos con consentimiento firmado. | M | 20 consentimientos registrados. |

## Cierre (semanas 25–26)

| ID | Historia | MoSCoW | CA esenciales |
|---|---|---|---|
| C-01 | Comando `limpiar_biometria` que elimina imágenes y plantillas del piloto y deja constancia. | M | Ejecución auditada; los archivos se sobrescriben antes de borrarse. |
| C-02 | Informe de métricas frente a la Tabla 4 para el Capítulo IV. | M | Exportable en CSV y con gráficos. |
| C-03 | Documentación final (manual de usuario e instalación). | M | En `docs/`. |

## Fuera del alcance (Won't en esta versión)

- W-01: API oficial de WhatsApp Business (queda preparada la interfaz `CanalNotificacion`).
- W-02: Puesta en marcha en VPS o producción.
- W-03: Integración con sistemas de Gendarmería, Carabineros o tribunales.
- W-04: Uso como medio de prueba judicial.
- W-05: App instalable.
