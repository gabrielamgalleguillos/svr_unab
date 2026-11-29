# SVR: Sistema de Verificación Remota de Cumplimiento de Penas Sustitutivas

Sitio web que permite a Carabineros de Chile priorizar la fiscalización presencial de personas en reclusión parcial nocturna bajo su control (la remisión condicional la controla Gendarmería y queda fuera del alcance). Cada persona se enrola una vez con su cédula y una verificación facial; luego recibe enlaces de verificación (WhatsApp, SMS o correo) donde se comprueba su identidad y su ubicación. El sistema clasifica cada caso y entrega a Carabineros un listado priorizado.

Proyecto de título · Ingeniería en Computación e Informática · Universidad Andrés Bello.

## Tecnologías

| Capa | Herramienta |
|---|---|
| Backend | Python 3.13 + Django 4.2 |
| Base de datos | MariaDB 10.4 (XAMPP) con PyMySQL |
| Frontend | HTML, Tailwind CSS, JavaScript nativo, Font Awesome |
| Tareas programadas | django-q2 (con la base de datos como broker) |
| Cifrado de imágenes | Fernet (`cryptography`) |
| Pruebas | pytest + pytest-django |

> Django 4.2 es la última versión compatible con el MariaDB 10.4 que trae XAMPP (Django 5 exige 10.5 o superior). Su soporte de seguridad terminó en abril de 2026; como el sistema se ejecuta en localhost y el piloto es acotado, se acepta como limitación del proyecto.

## Estructura

```
svr/                  configuración (settings/base.py, local.py, piloto.py)
apps/
  core/               usuarios, roles, auditoría, registro de accesos, RUN, cifrado
  personas/           personas controladas, domicilio y geocerca
  biometria/          enrolamiento, imágenes cifradas y comparaciones faciales
  verificacion/       instancias de control, tokens e intentos de verificación
  notificaciones/     bitácora de envíos
  priorizacion/       clasificación (motor de reglas) y visitas presenciales
  reportes/           monitor de disponibilidad
templates/            plantillas HTML
static/               CSS y JavaScript
```

## Instalación en Windows

Requisitos: XAMPP (con MySQL/MariaDB iniciado), Python 3.13 y Git.

1. Clonar el repositorio y crear el entorno virtual:

   ```powershell
   cd C:\xampp\htdocs_tesis
   py -3.13 -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. Crear la base de datos y el usuario de la aplicación (desde el panel de XAMPP iniciar MySQL; luego, reemplazando `CLAVE`):

   ```powershell
   C:\xampp\mysql\bin\mysql.exe -u root
   ```

   ```sql
   CREATE DATABASE svr_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   CREATE USER 'svr_app'@'localhost' IDENTIFIED BY 'CLAVE';
   CREATE USER 'svr_app'@'127.0.0.1' IDENTIFIED BY 'CLAVE';
   GRANT ALL PRIVILEGES ON svr_db.* TO 'svr_app'@'localhost';
   GRANT ALL PRIVILEGES ON svr_db.* TO 'svr_app'@'127.0.0.1';
   -- Base de datos que crean las pruebas automáticas
   GRANT ALL PRIVILEGES ON test_svr_db.* TO 'svr_app'@'localhost';
   GRANT ALL PRIVILEGES ON test_svr_db.* TO 'svr_app'@'127.0.0.1';
   FLUSH PRIVILEGES;
   ```

3. Copiar `.env.example` a `.env` y completar `SECRET_KEY`, `DB_PASSWORD` y `CLAVE_CIFRADO_BIOMETRIA` (los comandos para generarlas están en el mismo archivo).

4. Crear las tablas, los roles y el primer usuario administrador:

   ```powershell
   .venv\Scripts\python.exe manage.py migrate
   .venv\Scripts\python.exe manage.py crear_roles
   .venv\Scripts\python.exe manage.py createsuperuser
   ```

5. Levantar el sitio y entrar a <http://localhost:8000>:

   ```powershell
   .venv\Scripts\python.exe manage.py runserver
   ```

   En otra terminal, el procesador de tareas en segundo plano (importación desde Excel, comparación facial y envíos):

   ```powershell
   .venv\Scripts\python.exe manage.py qcluster
   ```

Las cuentas de funcionarios se crean en **Administración → Usuarios**, asignando el grupo *Administrador de casos* o *Funcionario de Carabineros*.

### Correo en desarrollo (Mailpit)

Descargar `mailpit-windows-amd64.zip` desde <https://github.com/axllent/mailpit/releases>, descomprimir y ejecutar:

```powershell
mailpit.exe --listen 127.0.0.1:8025 --smtp 127.0.0.1:1025
```

Los correos enviados por el sistema se ven en <http://localhost:8025>.

### Controles y notificaciones (Sprint 2)

Registrar una vez la revisión que corre cada minuto (crea los controles diarios, reintenta envíos, reemplaza enlaces expirados y cierra las ventanas vencidas). Funciona mientras `qcluster` esté abierto:

```powershell
.venv\Scripts\python.exe manage.py programar_tareas
```

La cadena de envío es WhatsApp → SMS → correo, partiendo por el canal preferido de cada persona. Un canal sin configurar se registra como fallido y se pasa al siguiente; por eso, sin más configuración, solo funciona el correo.

- **WhatsApp:** Evolution API (no oficial, solo para el piloto). Completar `WHATSAPP_URL`, `WHATSAPP_API_KEY` y `WHATSAPP_INSTANCIA` en `.env`.
- **SMS:** SMS Gateway for Android en modo servidor local. Completar `SMS_URL`, `SMS_USUARIO` y `SMS_CLAVE`.
- **Enlaces:** se arman con `SITIO_URL`. Con `scripts\tunel.ps1` se usa automáticamente la dirección pública del túnel.

### Priorización para Carabineros (Sprint 3)

Pantallas en `/priorizacion/`, solo para el rol *Funcionario de Carabineros*:

| Pantalla | Ruta |
|---|---|
| Listado priorizado, con filtros por fecha, comuna y prioridad | `/priorizacion/` |
| Exportación del listado en CSV (queda auditada) | `/priorizacion/exportar.csv` |
| Mapa con domicilio, geocerca y última ubicación reportada | `/priorizacion/mapa/` |
| Registro y edición de visitas presenciales (cada funcionario edita solo las suyas) | `/priorizacion/visitas/` |
| Revisión manual de verificaciones con falla biométrica | `/priorizacion/revision/` |
| Indicadores y reducción de visitas a cumplidores | `/priorizacion/indicadores/` |

El motor de reglas (`apps/priorizacion/reglas.py`, versión 1) clasifica cada control al cerrarse: al completarse, al vencer o cuando se reutiliza su enlace. Evalúa las reglas en orden y guarda la primera que aplica, con su versión y las entradas evaluadas:

| Orden | Regla | Condición | Resultado | Prioridad |
|---|---|---|---|---|
| 1 | R-SEG-01 | Se intentó reutilizar el enlace | Alerta de seguridad | Alta |
| 2 | R-TMP-01 | Venció, o la selfie llegó después de la ventana | No verificó a tiempo | Alta |
| 3 | R-GEO-01 | Fuera de la geocerca y rostro aceptado | Fuera de la geocerca | Alta |
| 4 | R-MIX-01 | Fuera de la geocerca y rostro no aceptado | Fuera de la geocerca y falla biométrica | Alta |
| 5 | R-BIO-01 | Dentro de la geocerca y rostro no aceptado | Falla biométrica | Media |
| 6 | R-PRE-01 | Precisión del GPS sobre 100 m | GPS de baja precisión | Media |
| 7 | R-OK-01 | Dentro de la geocerca, rostro aceptado y a tiempo | Cumplimiento verificado | Baja |

En la revisión manual, confirmar la identidad deja el caso como R-MAN-01 (verificado si estaba dentro de la geocerca y alerta de GPS si estaba fuera) y conserva la regla original.

**Reducción de visitas a cumplidores (OE3)** = 1 − visitas con la persona presente ÷ (controles verificados + visitas con la persona presente). Supone que sin el SVR se visitaría a todos los cumplidores y que un control verificado corresponde a una persona que cumple.

### Probar en el celular (túnel HTTPS con cloudflared)

Los navegadores solo permiten usar la cámara y el GPS en sitios HTTPS (o en `localhost`). Para abrir el sitio desde un celular, en cualquier red (incluso con datos móviles), se usa un túnel gratuito de Cloudflare, sin cuenta y sin instalar nada en el teléfono:

1. Instalar cloudflared (una sola vez):

   ```powershell
   winget install --id Cloudflare.cloudflared
   ```

2. Iniciar el túnel desde la raíz del proyecto:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\tunel.ps1
   ```

3. Abrir en el celular la dirección `https://….trycloudflare.com` que aparece en la salida.

El script abre primero el túnel y luego levanta el servidor y el procesador de tareas con `SITIO_URL` apuntando a la dirección pública, así los enlaces enviados abren en el celular. También inicia Mailpit si no estaba corriendo. `Ctrl+C` cierra todo lo que abrió. La dirección cambia cada vez que se inicia. Mientras el túnel está abierto el sitio es accesible desde internet: en modo túnel se desactiva `DEBUG` y las cookies viajan solo por HTTPS, pero conviene cerrarlo al terminar cada prueba.

### Problema conocido de XAMPP

Si al crear usuarios aparece `Got error 176 "Read page with wrong checksum" from storage engine Aria`, la tabla de permisos de MariaDB está dañada (suele pasar cuando XAMPP se cierra de forma abrupta). Se repara con:

```sql
REPAIR TABLE mysql.db;
```

## Pruebas

```powershell
.venv\Scripts\python.exe -m pytest
```

Las pruebas crean y eliminan su propia base de datos (`test_svr_db`).

## Roles

| Rol | Puede |
|---|---|
| Administrador de casos (Carabineros) | Dar de alta y de baja a personas, ver enrolamientos e imágenes biométricas (con auditoría) |
| Funcionario de Carabineros | Ver el listado priorizado, el mapa y los indicadores; lanzar verificaciones aleatorias; registrar visitas presenciales; resolver la revisión manual de verificaciones (viendo las imágenes, con auditoría) |
| Persona controlada | No tiene cuenta: accede solo mediante el enlace de verificación |

## Protección de datos (Ley N.º 21.719)

- Las imágenes biométricas se guardan cifradas en `almacen_biometrico/`; la base de datos solo guarda la ruta y el hash SHA-256.
- Cada acceso a una imagen queda registrado.
- Todo acceso al sitio queda registrado con dispositivo y navegador.
- `.env`, las imágenes y los respaldos están excluidos del repositorio.
