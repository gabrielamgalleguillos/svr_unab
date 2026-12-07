# QA-05: respaldo y restauración

- **Fecha:** 07-12-2026, etapa de calidad.
- **Criterio de aceptación (backlog):** respaldo con `mysqldump`, con los archivos cifrados incluidos; restauración probada en una base vacía.
- **Resultado:** **aceptado.**

## Comandos

| Comando | Qué hace |
|---|---|
| `manage.py respaldar` | Crea `respaldos/AAAA-MM-DD_HHMMSS/` con tres elementos (ver abajo) |
| `manage.py restaurar_respaldo <carpeta> --base svr_restauracion --eliminar` | Crea la base vacía y carga el volcado, verifica el respaldo (ver abajo) y borra la base de prueba |

**Contenido del respaldo** (`respaldar`):

- **El volcado de la base:** `mysqldump` en una transacción consistente.
- **La copia de las imágenes:** ya van cifradas.
- **`manifiesto.json`:** filas por tabla y SHA-256 de cada archivo.

**Verificación de la restauración** (`restaurar_respaldo`):

- que cada tabla tenga las mismas filas que el manifiesto;
- que cada imagen esté íntegra (su SHA-256);
- que cada imagen se descifre con la clave actual y coincida con el hash registrado en la base.

### Resguardos

- **Bases protegidas:** la restauración se niega a usar `svr_db`, `test_svr_db` o las bases del sistema, y exige una base que no exista.
- **Volcado alterado:** si el volcado no coincide con su SHA-256, la restauración no empieza.
- **Contraseña de la base:** se entrega a `mysqldump` y `mysql` por la variable `MYSQL_PWD`, nunca en la línea de comandos.
- **Clave de cifrado:** **no** se copia al respaldo. Guardarla junto a las imágenes anularía el cifrado; debe respaldarse aparte (pendiente D2 de `qa-dpia.md`).
- **Fuera del repositorio:** la carpeta `respaldos/` está en `.gitignore`.

## Prueba realizada

| Paso | Resultado |
|---|---|
| Respaldo de `svr_db` | `respaldos/2026-12-07_132139`: 33 tablas, 2.222 filas, 3 imágenes cifradas (1,1 MB) |
| Permiso para la base de prueba | Gabriela otorgó a `svr_app` permisos solo sobre `svr_restauracion` |
| Restauración en `svr_restauracion` (vacía) | Las 33 tablas y las 2.222 filas son iguales al manifiesto |
| Imágenes | Las 3 están íntegras y se descifraron con la clave actual; su contenido coincide con el hash registrado |
| Limpieza | La base `svr_restauracion` se eliminó al terminar; en el servidor solo queda `svr_db` del proyecto |
| Pruebas automatizadas | `apps/core/tests/test_respaldo.py`: comprueba que no se restaura sobre bases protegidas y que se rechaza un volcado alterado |

## Uso en el piloto

- **Antes de empezar:** ejecutar `manage.py respaldar` al inicio del piloto y luego cada día, por ejemplo al terminar la ventana de control.
- **Copia externa:** copiar la carpeta del respaldo a un medio externo.
- **Clave de cifrado:** guardar su copia en un lugar distinto de esa carpeta.
