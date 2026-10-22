# SVR: Sistema de Verificación Remota de Cumplimiento de Penas Sustitutivas

Sitio web que permite a Carabineros de Chile priorizar la fiscalización presencial de personas con remisión condicional o reclusión nocturna. Cada persona se enrola una vez con su cédula y una verificación facial; luego recibe enlaces de verificación (WhatsApp, SMS o correo) donde se comprueba su identidad y su ubicación. El sistema clasifica cada caso y entrega a Carabineros un listado priorizado.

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
  core/               usuarios, roles, auditoría, registro de accesos, RUT, cifrado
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

Las cuentas de funcionarios se crean en **Administración → Usuarios**, asignando el grupo *Administrador de casos* (Gendarmería) o *Funcionario de Carabineros*.

### Correo en desarrollo (Mailpit)

Descargar `mailpit-windows-amd64.zip` desde <https://github.com/axllent/mailpit/releases>, descomprimir y ejecutar:

```powershell
mailpit.exe --listen 127.0.0.1:8025 --smtp 127.0.0.1:1025
```

Los correos enviados por el sistema se ven en <http://localhost:8025>.

### Probar en el celular (HTTPS local con mkcert)

Los navegadores solo permiten usar la cámara y el GPS en sitios HTTPS (o en `localhost`). Para abrir el sitio desde un celular en la misma red Wi-Fi:

1. Instalar mkcert y generar el certificado para `localhost` y la IP del PC (ver la IP con `ipconfig`):

   ```powershell
   winget install --id FiloSottile.mkcert --exact
   mkdir certificados
   mkcert -cert-file certificados\svr-local.pem -key-file certificados\svr-local-key.pem localhost 127.0.0.1 IP_DEL_PC
   copy "$(mkcert -CAROOT)\rootCA.pem" certificados\mkcert-rootCA.crt
   ```

2. Agregar la IP en `ALLOWED_HOSTS` del `.env` y levantar el servidor HTTPS en el puerto 8443:

   ```powershell
   .venv\Scripts\python.exe manage.py runserver_plus 0.0.0.0:8443 --cert-file certificados/svr-local.pem --key-file certificados/svr-local-key.pem
   ```

3. Instalar `certificados\mkcert-rootCA.crt` en el celular:
   - **iPhone:** enviarlo por correo y abrirlo en Mail → *Ajustes → General → VPN y gestión de dispositivos* → instalar el perfil → *Ajustes → General → Información → Ajustes de confianza de certificados* → activar **mkcert**.
   - **Android:** *Ajustes → Seguridad → Cifrado y credenciales → Instalar un certificado → Certificado de CA*.

4. Abrir `https://IP_DEL_PC:8443` en el celular.

`rootCA-key.pem` (en la carpeta de `mkcert -CAROOT`) nunca se comparte. La carpeta `certificados/` está excluida del repositorio. Al terminar el proyecto, borrar el perfil del celular.

En el piloto no se usa mkcert: el sitio se expone con `cloudflared`, que entrega un certificado válido para cualquier celular sin instalar nada.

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
| Administrador de casos (Gendarmería) | Dar de alta y de baja a personas, ver enrolamientos e imágenes biométricas (con auditoría) |
| Funcionario de Carabineros | Ver el listado priorizado, lanzar verificaciones aleatorias y registrar visitas presenciales |
| Persona controlada | No tiene cuenta: accede solo mediante el enlace de verificación |

## Protección de datos (Ley N.º 21.719)

- Las imágenes biométricas se guardan cifradas en `almacen_biometrico/`; la base de datos solo guarda la ruta y el hash SHA-256.
- Cada acceso a una imagen queda registrado.
- Todo acceso al sitio queda registrado con dispositivo y navegador.
- `.env`, las imágenes y los respaldos están excluidos del repositorio.
