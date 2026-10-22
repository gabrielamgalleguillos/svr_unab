# Decisiones técnicas y diferencias con el informe

Registro de decisiones (DT) que contradicen o precisan el informe «rev jp» (22-10-2026). Cada una requiere actualizar el informe antes de implementarse.

**Aprobación:** DT-01 a DT-12 aprobadas por la Product Owner el 22-10-2026.

| ID | Tema | Informe (rev jp) | Prompt de desarrollo | Sección del informe a actualizar | Estado |
|---|---|---|---|---|---|
| DT-01 | Biometría | Servicio externo de verificación biométrica (KYC) (Tabla 8, OE1, Tabla 12 R1) | DeepFace local en el servidor y face-api en el navegador | 2.5 OE1, Tabla 8, Tabla 9, R1, R2, R10, Glosario (KYC) | Aprobada |
| DT-02 | WhatsApp | WhatsApp Business API oficial (Tabla 8 y Tabla 9) | Evolution API (no oficial, vinculada por QR, solo para el piloto) | Tabla 8, Tabla 9, R7, R10, FODA (amenazas) | Aprobada |
| DT-03 | SMS | «SMS de respaldo» con proveedor pagado (Tabla 9) | SMS Gateway for Android | Tabla 8, Tabla 9 | Aprobada |
| DT-04 | Infraestructura | VPS Ubuntu, nginx, Gunicorn y Certbot (Tabla 8); R6 sobre la caída del VPS | Solo localhost; piloto expuesto con cloudflared; HTTPS con mkcert | Tabla 8, Tabla 9, R6, 2.7 (alcance). También responde al comentario del profesor «¿se llegará a la puesta en marcha?»: **no**, y los costos de la Tabla 9 quedan como referencia para una futura puesta en marcha | Aprobada |
| DT-05 | Base de datos | «MySQL / MariaDB» | MySQL 8. XAMPP trae MariaDB 10.4, que **Django 5.x no soporta** (exige 10.5 o superior) | Tabla 8 (precisar versión) | Aprobada: MySQL 8 Community en el puerto 3307, para convivir con XAMPP |
| DT-06 | Cronograma | 12 semanas; Sprint 1 en las semanas 3–4 (Tabla 7) | Semanas 12–26; Sprint 1 en las semanas 15–16 (alineado con el comentario del profesor: Gantt de 26 semanas) | 2.4, 2.5 (semanas de cada OE), Tabla 7, Figura 5, 3.10 | Aprobada |
| DT-07 | Notificaciones | Tabla 7 las ubica en el Sprint 3, pero OE2 y la Tabla 4 en OE2 | Sprint 2 (OE2) | Tabla 7 (corregir inconsistencia interna) | Aprobada: seguir OE2 |
| DT-08 | Flujo 5 (Gendarmería) | La Tabla 10 tiene 4 flujos más «Acceso general»; no incluye alta y baja por Gendarmería | 5 flujos; Gendarmería como tercera entidad externa | Tabla 10, Figura 6 (si no la incluye) | Aprobada |
| DT-09 | Numeración de tablas | Tabla 8 = herramientas, Tabla 10 = controles, Tabla 7 = cronograma | El prompt cita Tabla 10 = stack, Tabla 12 = controles, Tabla 14 = cronograma | — | Aprobada: se usa la numeración del «rev jp» hasta recibir una versión nueva |
| DT-10 | Anti-spoofing | — | `DeepFace.verify(anti_spoofing=True)` | — | Aprobada: anti-spoofing solo sobre la selfie (la foto de la cédula es, por definición, una foto de una foto); se valida en el spike |
| DT-11 | Consentimiento | No mencionado explícitamente | No mencionado | 2.8 / R5: la Ley 21.719 rige desde el 1-12-2026, **antes del piloto**; los datos biométricos son sensibles y requieren consentimiento expreso | Aprobada: historia S1-09 y P-04 |
| DT-12 | Límite del GPS | — | Geocerca calculada en el servidor | R3: el servidor calcula la distancia, pero las coordenadas las reporta el navegador y pueden falsearse con apps de ubicación simulada. Declararlo como limitación | Aprobada: documentar como limitación |
