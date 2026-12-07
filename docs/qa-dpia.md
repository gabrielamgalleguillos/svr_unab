# QA-06: checklist de evaluación de impacto en protección de datos (DPIA)

- **Fecha:** 07-12-2026, etapa de calidad.
- **Norma de referencia:** Ley N.º 21.719, que regula la protección y el tratamiento de los datos personales. Rige desde el 15-10-2027, según la Ley N.º 21.855. Durante el proyecto rige la Ley N.º 19.628, pero el sistema se diseña desde ya conforme a la Ley N.º 21.719, como declara el informe.
- **Alcance:** el piloto académico con 5 usuarios amistosos (semanas 23 y 24), en un equipo local expuesto por un túnel HTTPS.
- **Criterio de aceptación (backlog):** checklist actualizado en `docs/`.
- **Resultado:** el tratamiento del piloto es **aceptable** con las medidas implementadas. Quedan 2 pendientes en la sección 7 (el D1 ya se resolvió).

> Este checklist es una evaluación técnica del proyecto, no una asesoría legal. Para una puesta en marcha real con Carabineros, la DPIA debe hacerla la institución con su encargado de protección de datos, y ajustarse a los reglamentos de la Agencia de Protección de Datos Personales.

## 1. Descripción del tratamiento

| Aspecto | Piloto |
|---|---|
| Finalidad | Comprobar a distancia que la persona en reclusión parcial nocturna está en su domicilio durante su horario de control, y priorizar las visitas de Carabineros |
| Titulares | 5 usuarios amistosos que aceptan participar. No hay personas condenadas reales |
| Usuarios del sistema | Administrador de casos y funcionarios de Carabineros (en el piloto, cuentas de prueba) |
| Responsable | La autora del proyecto, como responsable del piloto académico |
| Base de licitud | Consentimiento expreso, informado y registrado (versión y hash del texto, fecha, IP y navegador) |
| Decisiones automatizadas | El motor de reglas **clasifica y prioriza**, pero no decide nada con efecto jurídico: la visita y cualquier medida las decide un funcionario. Los casos biométricos dudosos pasan a revisión manual |

## 2. Inventario de datos

| Dato | Categoría | Dónde se guarda | Protección | Conservación |
|---|---|---|---|---|
| RUN, nombres, teléfono, correo | Identificación | MariaDB (`svr_db`) | Acceso por rol | Hasta el cierre del proyecto |
| Domicilio y geocerca | Personal | MariaDB | Acceso por rol | Hasta el cierre del proyecto |
| Foto de la cédula y selfies | **Sensible (biométrico)** | Disco, cifradas con Fernet; en la BD solo ruta y hash | Cifrado en reposo; acceso con permiso y auditado | Hasta el término del piloto; se eliminan con `suprimir_biometria` |
| Ubicación exacta de cada verificación | **Sensible (geolocalización)** | MariaDB | Acceso por rol (Carabineros) | Hasta el término del piloto; se borra con `suprimir_biometria` (se conservan la distancia y si estaba dentro de la geocerca) |
| Resultado de la comparación facial | Derivado biométrico | MariaDB (`Comparacion`) | La persona nunca lo ve; acceso por rol | Hasta el cierre del proyecto |
| Clasificación y visitas | Personal | MariaDB | Acceso por rol (Carabineros) | Hasta el cierre del proyecto |
| Accesos, auditoría y consentimientos | Trazabilidad | MariaDB | Solo superusuario | Hasta el cierre del proyecto |

## 3. Terceros que reciben datos

| Tercero | Qué recibe | Medida |
|---|---|---|
| Nominatim (OpenStreetMap) | El texto del domicilio, **sin nombre ni RUN**, una sola vez al registrar a la persona | Mínimo necesario. Alternativa: marcar el punto en el mapa, que no consulta a Nominatim. En una puesta en marcha: servidor propio de geocodificación |
| WhatsApp (por Evolution API, no oficial) | Teléfono y texto del aviso con el enlace | El mensaje no incluye datos del caso. En una puesta en marcha: API oficial (ya recomendado en el informe) |
| Operador telefónico (SMS) | Teléfono y texto del aviso | Mismo mensaje, sin datos del caso |
| Cloudflare (túnel) | El tráfico cifrado entre el celular y el equipo; Cloudflare termina el TLS | Solo mientras corre el túnel. En una puesta en marcha: servidor propio con certificado |
| CDN de Tailwind, Font Awesome, Leaflet y Chart.js | La IP y el navegador de quien abre la página | No reciben datos del caso; face-api y sus modelos se sirven desde el propio sitio. En una puesta en marcha: servir todo desde el sitio (hallazgo H6 de `qa-seguridad.md`) |

Ninguna imagen biométrica ni ubicación sale del equipo: la comparación facial (DeepFace) se ejecuta en el servidor local.

## 4. Principios de la ley

| Principio | Estado | Cómo se cumple |
|---|---|---|
| Licitud y lealtad | ✅ | Consentimiento expreso antes de cualquier captura; participación voluntaria |
| Finalidad | ✅ | Los datos se usan solo para verificar la permanencia y priorizar visitas; el consentimiento lo dice |
| Proporcionalidad (minimización) | ✅ | Ubicación solo al verificar, no un seguimiento continuo. Del enlace solo se guarda el hash. Imágenes reducidas y sin metadatos EXIF. Comparación 1:1, no búsqueda en una base de rostros |
| Calidad | ✅ | Validación del RUN, geocodificación revisable en el mapa y revisión manual de los casos dudosos |
| Responsabilidad | ✅ | Auditoría de cambios, registro de accesos y de cada visualización de imágenes; este checklist |
| Seguridad | ✅ | Ver `docs/qa-seguridad.md` (QA-03) |
| Transparencia e información | ✅ | El consentimiento explica qué datos, para qué, cómo se protegen, por cuánto tiempo, los derechos y el correo para ejercerlos (versión 1.1; D1 resuelto) |
| Confidencialidad | ✅ | Acceso por rol; la persona nunca ve puntajes ni motivos |

## 5. Derechos de los titulares

| Derecho | Estado | Cómo se atiende en el piloto |
|---|---|---|
| Acceso | ✅ | La responsable entrega la ficha y los registros de la persona |
| Rectificación | ✅ | El administrador de casos edita los datos; el cambio queda auditado |
| Supresión y retiro del consentimiento | ✅ | Baja lógica de la persona y `suprimir_biometria --run …`, auditado (**nuevo en QA-06**) |
| Oposición | ✅ | Baja de la persona: deja de recibir controles |
| No ser objeto de decisiones automatizadas | ✅ | La clasificación solo prioriza; las decisiones las toma un funcionario y hay revisión manual |
| Portabilidad | — | No aplica al piloto |

## 6. Riesgos y medidas

| Riesgo (informe) | Medida implementada | Riesgo residual |
|---|---|---|
| R4: filtración de imágenes o ubicaciones | Cifrado Fernet; acceso por rol y auditado; HTTPS; límite de intentos de ingreso; supresión al término del piloto | Bajo |
| R13: suplantación de identidad | Comparación facial en el servidor, anti-suplantación, prueba de vida y revisión manual | Medio (se medirá en el piloto) |
| R15: *net-widening* (más control que el que fijó el tribunal) | Solo personas ya sujetas a control; ventana de 2 horas dentro de su horario; sin seguimiento continuo | Bajo en el piloto; para una puesta en marcha, revisión ética y legal con Carabineros |
| Decisión automatizada errónea | Reglas versionadas con sus entradas guardadas; revisión manual; la visita la decide un funcionario | Bajo |
| Pérdida de la clave de cifrado | La clave está en `.env`; se respalda aparte (QA-05) | Bajo, tras QA-05 |

### Protocolo ante una brecha de datos

Lo exige el plan de riesgos del informe (R4).

1. **Contener.** Cerrar el túnel (Ctrl+C en la ventana de `scripts/tunel.ps1`) y cambiar las contraseñas de las cuentas.
2. **Evaluar.** Revisar `RegistroAcceso`, `Auditoria`, `AccesoImagen` y `EventoSeguridad` para saber qué datos y qué personas se vieron afectados.
3. **Notificar** dentro de 72 horas, como fija el informe: a las personas afectadas y a la profesora guía. Cuando la Ley 21.719 esté vigente, también a la Agencia de Protección de Datos Personales.
4. **Registrar** el incidente y las medidas tomadas.

## 7. Pendientes antes de enrolar a los usuarios del piloto

| # | Pendiente | Responsable |
|---|---|---|
| D1 | ✅ Resuelto el 07-12-2026: el consentimiento (versión 1.1) indica el correo gabriela.tesis.unab@gmail.com para ejercer los derechos o retirar el consentimiento. Cada aceptación guarda la versión y el hash del texto | Gabriela (contacto elegido) |
| D2 | Respaldar la clave de cifrado fuera del equipo; sin ella, las imágenes no se recuperan | QA-05 |
| D3 | Al cierre (semanas 25 y 26): ejecutar `suprimir_biometria --todas --motivo "Cierre del piloto" --confirmar` y dejar la evidencia en el acta de cierre | Gabriela, en el cierre |
