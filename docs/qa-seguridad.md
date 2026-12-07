# QA-03: revisión de seguridad

- **Fecha:** 07-12-2026, etapa de calidad.
- **Versión revisada:** rama `main` después de `b7b2f40`, con los cambios de la etapa de calidad.
- **Criterio de aceptación (backlog):** checklist en este archivo; sin hallazgos críticos abiertos.
- **Resultado:** **aceptado.** No quedan hallazgos críticos ni altos abiertos. Tres hallazgos se corrigieron. Tres se aceptan para el piloto, con su justificación. Dos verificaciones quedan pendientes; están en la sección 4.

## 1. Cómo se revisó

- **Lectura del código y la configuración:** se revisaron vistas, formularios, plantillas, *middleware*, *settings* y `.gitignore`.
- **Revisión automática de Django:** se ejecutó `manage.py check --deploy` en modo túnel (`SVR_TUNEL=1`, la configuración que se usa con el celular y en el piloto).
- **Pruebas automatizadas nuevas:** están en `apps/core/tests/test_seguridad.py`.
  - Un barrido de **todas** las rutas con nombre del sitio. Comprueba que ninguna pantalla interna responde sin sesión, por GET ni por POST.
  - Las pruebas del límite de intentos de ingreso.
  - Las cabeceras de seguridad.
- **Pruebas de los sprints anteriores:** se suman a lo anterior. Cubren permisos por rol, enlaces, bloqueo por RUN, reutilización de enlaces y acceso auditado a imágenes.

## 2. Checklist

### 2.1 Roles y control de acceso (OWASP A01)

| Control | Estado | Evidencia |
|---|---|---|
| Toda pantalla interna exige sesión | ✅ | Barrido de rutas: sin sesión responde 302 al ingreso, 403, 404 o 405, nunca 200 |
| Cada pantalla exige su rol (administrador de casos o Carabineros) | ✅ | `roles.rol_requerido`; pruebas de permisos en cada módulo |
| Solo el superusuario administra cuentas | ✅ | `apps/core/tests/test_usuarios.py` |
| Las imágenes biométricas solo se ven con permiso y cada vista queda auditada | ✅ | `AccesoImagen`; `test_ver_imagen_queda_auditado` |
| Una visita solo la edita su autor | ✅ | `test_solo_el_autor_edita_su_visita` |
| Un caso de otra persona no se puede asociar a una visita | ✅ | `test_caso_de_otra_persona_no_se_asocia` |
| Rutas públicas por diseño | ✅ | Ingreso, `/salud/`, los enlaces de un solo uso de la persona y dos maquetas con datos ficticios fijos |

### 2.2 Enlaces (tokens) de un solo uso

| Control | Estado | Evidencia |
|---|---|---|
| Valor aleatorio de 256 bits (`secrets.token_urlsafe(32)`) | ✅ | `apps/verificacion/tokens.py` |
| En la base de datos solo se guarda el hash SHA-256 | ✅ | `test_solo_se_guarda_el_hash_y_expira_en_2_horas` |
| Vigencia de 2 horas (verificación) y de 24 horas (enrolamiento) | ✅ | Pruebas del Sprint 2 y del Sprint 1 |
| Bloqueo de 15 minutos tras 3 RUN incorrectos | ✅ | `test_tres_run_incorrectos_bloquean_15_minutos` |
| Reutilización desde otro dispositivo: respuesta 410 y alerta R-SEG-01 | ✅ | Pruebas del Sprint 2 y de integración; también probado con un celular real el 29-11-2026 |
| Un enlace de enrolamiento no sirve para verificar | ✅ | `test_token_de_enrolamiento_no_sirve_para_verificar` |
| Un enlace falso no revela datos | ✅ | `test_enlaces_publicos_con_token_falso_no_revelan_nada` |
| El navegador nunca recibe el resultado de la comparación ni de la geocerca | ✅ | `test_ninguna_respuesta_publica_revela_el_resultado` |

### 2.3 OWASP Top 10 (2021)

| Riesgo | Estado | Cómo se aborda |
|---|---|---|
| A01 Control de acceso roto | ✅ | Ver 2.1 |
| A02 Fallas criptográficas | ✅ | Imágenes cifradas con Fernet (AES-128-CBC con HMAC-SHA256), con hash del archivo. Claves solo en `.env`. HTTPS de punta a punta con el túnel. Contraseñas con PBKDF2 de Django. Cookies `Secure` en modo túnel |
| A03 Inyección (SQL, HTML) | ✅ | Todo el acceso a datos es por el ORM; la única consulta directa es `SELECT 1` del monitor. Las plantillas escapan por defecto. `\|safe` solo se usa con contenido generado por el propio servidor: el SVG del QR y el texto del consentimiento |
| A04 Diseño inseguro | ✅ | El servidor decide: la comparación facial, la distancia y la clasificación nunca dependen del navegador |
| A05 Configuración de seguridad incorrecta | ✅ | `DEBUG=False` en modo túnel y en el piloto. `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS` acotados. Ver los hallazgos H3 y H5 |
| A06 Componentes vulnerables o desactualizados | ⚠️ | Ver el hallazgo H4 (Django 4.2) y el pendiente P1 |
| A07 Fallas de identificación y autenticación | ✅ | Límite de intentos de ingreso (hallazgo H1, corregido). Validadores de contraseña de Django. Sesión de 8 horas. El `/admin/` usa el mismo ingreso (H2, corregido) |
| A08 Fallas de integridad de software y datos | ✅ | Hash SHA-256 de cada imagen cifrada. La clasificación guarda la regla, su versión y los datos evaluados. Ver el pendiente P2 |
| A09 Fallas en el registro y monitoreo | ✅ | `RegistroAcceso` (dispositivo, navegador, IP y respuesta), `Auditoria`, `AccesoImagen` y `EventoSeguridad`. Monitor `/salud/` |
| A10 Falsificación de solicitudes del lado del servidor (SSRF) | ✅ | El servidor solo llama a URL fijas del `.env` (Nominatim, WhatsApp, SMS); nunca a una URL que envíe el usuario |

### 2.4 Cabeceras, CSRF, cookies y límite de solicitudes

| Control | Estado | Evidencia |
|---|---|---|
| `X-Frame-Options: DENY` (contra *clickjacking*) | ✅ | `test_cabeceras_de_seguridad` |
| `X-Content-Type-Options: nosniff` | ✅ | `test_cabeceras_de_seguridad` |
| `Referrer-Policy: same-origin` | ✅ | `test_cabeceras_de_seguridad` |
| HSTS en modo túnel y en el piloto | ✅ | `SECURE_HSTS_SECONDS = 3600` (H3) |
| CSRF en todos los formularios; ninguna vista con `csrf_exempt` | ✅ | Búsqueda en el código; el cierre de sesión es por POST |
| Cookies de sesión y CSRF con `Secure` en modo túnel | ✅ | `svr/settings/local.py` y `svr/settings/piloto.py` |
| Límite de intentos: RUN en los enlaces | ✅ | 3 errores bloquean 15 minutos |
| Límite de intentos: ingreso de funcionarios | ✅ | 5 errores por correo o 20 por IP bloquean 15 minutos (H1) |
| Tamaño de las imágenes subidas | ✅ | Máximo 8 MB por imagen. Se valida el formato y la resolución; se quitan los metadatos EXIF |
| Tamaño de la planilla de importación | ✅ | Máximo 1 MB; solo `.xlsx` |

### 2.5 Secretos y datos en el repositorio

| Control | Estado | Evidencia |
|---|---|---|
| `.env` fuera del repositorio | ✅ | `.gitignore`; solo se versiona `.env.example`, sin valores reales |
| Imágenes, respaldos, `.sql` y `.csv` fuera del repositorio | ✅ | `.gitignore` (`almacen_biometrico/`, `media/`, `respaldos/`, `*.sql`, `*.csv`) |
| Ningún dato personal ni biométrico real versionado | ✅ | `git ls-files`: no hay imágenes, volcados ni planillas; los datos de prueba son ficticios |

## 3. Hallazgos

| # | Hallazgo | Severidad | Estado |
|---|---|---|---|
| H1 | El ingreso de funcionarios no limitaba los intentos fallidos. Con el sitio expuesto por el túnel, permitía probar contraseñas por fuerza bruta | Media | **Corregido.** 5 fallos por correo o 20 por IP bloquean 15 minutos, como el RUN de los enlaces (`apps/core/forms.py`) |
| H2 | El `/admin/` de Django tenía su propio formulario de ingreso, sin ese límite ni el registro de accesos del sistema | Media | **Corregido.** `/admin/login/` redirige al ingreso del sistema; el admin sigue exigiendo una cuenta de superusuario (`svr/urls.py`) |
| H3 | En modo túnel no se enviaba la cabecera HSTS (sí en `piloto.py`) | Baja | **Corregido.** `SECURE_HSTS_SECONDS = 3600` en modo túnel |
| H4 | Django 4.2 LTS terminó su soporte de seguridad en abril de 2026. Django 5.x exige MariaDB 10.5 o superior, y el XAMPP del proyecto tiene MariaDB 10.4, compartido con otros sistemas | Media | **Aceptado para el piloto.** El piloto dura dos semanas, con 5 usuarios, en un equipo local y expuesto solo mientras corre el túnel. Para una puesta en marcha: actualizar a MariaDB 10.11 y a Django 5.2 LTS |
| H5 | `SECURE_SSL_REDIRECT` no está activo (aviso W008 de `check --deploy`) | Baja | **Aceptado.** Desde internet solo se entra por el túnel, que es HTTPS. Redirigir rompería el acceso por `http://localhost` en el propio equipo |
| H6 | No hay una política de seguridad de contenido (CSP). Las plantillas cargan Tailwind y Font Awesome desde CDN | Baja | **Aceptado para el piloto.** No hay entradas de usuario sin escapar. Para una puesta en marcha: servir esos recursos desde el propio sitio y agregar una CSP |

## 4. Pendientes

| # | Pendiente | Por qué no se hizo |
|---|---|---|
| P1 | Revisar las dependencias contra bases de vulnerabilidades conocidas (por ejemplo, con `pip-audit`) | Requiere descargar la herramienta y su base de datos; se hará con la autorización de Gabriela |
| P2 | Probar la restauración del respaldo | Es la historia QA-05 |

## 5. Resultado de las pruebas

353 pruebas automatizadas aprobadas el 07-12-2026, incluidas las 57 de esta revisión (`apps/core/tests/test_seguridad.py`).
