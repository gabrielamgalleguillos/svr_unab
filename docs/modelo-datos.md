# Modelo de datos: SVR (propuesta)

**Estado:** aprobado el 22-10-2026. Motor: MySQL 8, `utf8mb4`, zona horaria `America/Santiago` (Django guarda en UTC con `USE_TZ=True` y muestra en hora de Chile).

Convenciones:
- `PK` clave primaria, `FK` clave foránea, `UQ` único, `IDX` índice.
- Todas las tablas tienen `creado_en`; las editables también `actualizado_en`.
- Los datos biométricos **nunca** se guardan en la BD: solo la ruta a un archivo cifrado (Fernet) y su hash SHA-256 para verificar integridad.
- Los tokens se guardan como **hash SHA-256**; el valor en claro solo existe en el enlace enviado.

## Diagrama entidad-relación (texto)

```
                         ┌───────────────────┐
                         │ core.Usuario      │  (AbstractUser; grupos AC / FC)
                         └─────────┬─────────┘
          creado_por / funcionario │ (1:N hacia casi todas las tablas de gestión)
                                   │
┌────────────────────┐  1:N  ┌─────▼──────────────────┐  1:1  ┌───────────────────────┐
│ personas.Domicilio │◄──────┤ personas.Persona       ├──────►│ biometria.Enrolamiento│
│ (geocerca)         │       │ Controlada             │       └──────────┬────────────┘
└────────────────────┘       └─────┬──────────┬───────┘                  │ 1:N
                                   │ 1:N      │ 1:N                      ▼
                    ┌──────────────▼───┐  ┌───▼──────────────────┐ ┌────────────────────────┐
                    │ verificacion.    │  │ personas.            │ │ biometria.ImagenCifrada│
                    │ InstanciaControl │  │ MovimientoPersona    │ └──────────┬─────────────┘
                    └──┬────┬─────┬────┘  │ (alta/baja/edición)  │            │ 1:N
                1:N    │    │1:1  │ 1:N   └──────────────────────┘            ▼
          ┌────────────▼┐  │  ┌──▼──────────────────────┐        ┌────────────────────────┐
          │verificacion.│  │  │ notificaciones.         │        │ core.AccesoImagen      │
          │Token        │  │  │ EnvioNotificacion       │        │ (auditoría)            │
          └──┬──────────┘  │  └─────────────────────────┘        └────────────────────────┘
       1:N   │             │1:1
   ┌─────────▼────────┐ ┌──▼──────────────────────────┐   1:N   ┌──────────────────────────┐
   │verificacion.     │ │ priorizacion.Clasificacion  ├────────►│ priorizacion.            │
   │IntentoVerificacion│ │ (resultado + regla)         │         │ VisitaPresencial         │
   └──┬───────────────┘ └─────────────────────────────┘         └──────────────────────────┘
      │ 1:N
   ┌──▼──────────────────────┐
   │ biometria.Comparacion   │  (puntaje, umbral, modelo, anti-spoofing)
   └─────────────────────────┘

Transversales: core.RegistroAcceso, core.Auditoria, verificacion.EventoSeguridad,
               reportes.ChequeoDisponibilidad, core.Consentimiento
```

## Entidades por app

### core

**Usuario** (extiende `AbstractUser`): funcionarios con cuenta. El rol se maneja con grupos de Django (`Administrador de casos`, `Funcionario de Carabineros`).
| Campo | Tipo | Notas |
|---|---|---|
| id | PK | |
| username, email, password | | estándar de Django (hash PBKDF2 o Argon2) |
| nombre_completo | varchar(150) | |
| institucion | enum(`GENCHI`, `CARABINEROS`) | |
| codigo_funcionario | varchar(30) NULL | evidencia del flujo 4 |

**RegistroAcceso**: evidencia del flujo «Acceso general».
`id`, `usuario_id FK NULL`, `token_id FK NULL`, `ruta`, `metodo`, `ip`, `user_agent`, `navegador`, `sistema_operativo`, `tipo_dispositivo` (móvil, tablet, escritorio), `codigo_respuesta`, `creado_en IDX`.

**Auditoria**: cambios hechos por usuarios.
`id`, `usuario_id FK`, `accion` (crear, editar, baja, ver_imagen, exportar…), `entidad`, `entidad_id`, `detalle JSON` (antes/después, sin datos biométricos), `ip`, `creado_en`.

**AccesoImagen**: auditoría específica de imágenes (Ley 21.719).
`id`, `usuario_id FK`, `imagen_id FK`, `motivo`, `ip`, `creado_en`.

**Consentimiento**:
`id`, `persona_id FK`, `version_texto`, `hash_texto`, `aceptado_en`, `ip`, `user_agent`.

### personas (flujo 5)

**PersonaControlada**: no tiene cuenta.
| Campo | Tipo | Notas |
|---|---|---|
| id | PK | |
| rut | varchar(10) UQ | normalizado `12345678-K`, validado con módulo 11 |
| nombres, apellidos | varchar | |
| telefono | varchar(15) | formato E.164 `+569…` |
| email | varchar NULL | |
| tipo_pena | enum(`REMISION_CONDICIONAL`, `RECLUSION_NOCTURNA`) | |
| hora_inicio_control, hora_fin_control | time | ventana diaria (por ejemplo, 22:00–06:00) |
| canal_preferido | enum(`WHATSAPP`, `SMS`, `CORREO`) | primer canal de la cadena |
| estado | enum(`PENDIENTE_ENROLAMIENTO`, `ACTIVA`, `REVISION_MANUAL`, `BAJA`) | |
| fecha_inicio_pena, fecha_fin_pena | date | |
| creado_por_id, actualizado_por_id | FK Usuario | |

**Domicilio**: se conserva el historial; solo uno está vigente.
`id`, `persona_id FK`, `direccion_texto`, `comuna`, `region`, `latitud DECIMAL(9,6)`, `longitud DECIMAL(9,6)`, `radio_metros SMALLINT` (50–100, valor por defecto 100), `fuente_geocodificacion` (NOMINATIM, MANUAL), `precision_geocodificacion` (ALTA = número de casa, MEDIA = calle, BAJA = barrio o comuna), `respuesta_nominatim JSON`, `vigente BOOL`, `geocodificado_en`, `creado_por_id FK`.

**MovimientoPersona**: evidencia del flujo 5.
`id`, `persona_id FK`, `tipo` (ALTA_MANUAL, ALTA_CSV, EDICION, BAJA), `usuario_id FK`, `detalle JSON`, `lote_importacion_id FK NULL`, `creado_en`.

**LoteImportacion**: `id`, `archivo_nombre`, `total_filas`, `aceptadas`, `rechazadas`, `errores JSON`, `usuario_id FK`, `creado_en`.

### biometria (OE1, flujo 1)

**Enrolamiento** (1:1 con Persona; se puede repetir si se rechaza, por eso es 1:N con «vigente»):
`id`, `persona_id FK`, `estado` (EN_CURSO, APROBADO, RECHAZADO, REVISION_MANUAL), `iniciado_en`, `finalizado_en`, `duracion_segundos` (métrica OE1), `revisado_por_id FK NULL`, `vigente BOOL`.

**ImagenCifrada**:
`id`, `tipo` (CEDULA, SELFIE_ENROLAMIENTO, SELFIE_VERIFICACION), `ruta_archivo` (relativa a `BIOMETRIA_ROOT`, fuera de `MEDIA`), `sha256`, `tamano_bytes`, `enrolamiento_id FK NULL`, `intento_id FK NULL`, `eliminada_en NULL` (comando de limpieza), `creado_en`.

**Comparacion**: evidencia del flujo 1.
| Campo | Notas |
|---|---|
| id | |
| imagen_referencia_id, imagen_sonda_id | FK ImagenCifrada |
| modelo | `Facenet512` o `ArcFace` |
| detector | por ejemplo `retinaface` u `opencv` |
| metrica_distancia | `cosine` |
| distancia, umbral | float |
| coincide | bool, calculado en el servidor |
| antispoofing_real | bool |
| antispoofing_puntaje | float |
| duracion_ms | |
| version_deepface | |
| creado_en | |

### verificacion (OE2, flujo 1)

**InstanciaControl**: una «obligación de verificar» de una persona.
`id`, `persona_id FK`, `tipo` (DIARIA, ALEATORIA, MANUAL, REENVIO), `ventana_inicio`, `ventana_fin` (incluye la tolerancia de 30 min), `estado` (PENDIENTE, EN_CURSO, COMPLETADA, EXPIRADA), `muestra_id FK NULL`, `solicitada_por_id FK NULL`, `creado_en`.

**MuestraAleatoria**: `id`, `funcionario_id FK`, `tamano`, `semilla`, `criterio JSON`, `creado_en`.

**Token**:
`id`, `instancia_id FK`, `token_hash CHAR(64) UQ`, `expira_en` (+2 h), `estado` (ACTIVO, USADO, EXPIRADO, BLOQUEADO), `usado_en NULL`, `intentos_rut SMALLINT`, `bloqueado_hasta NULL`, `reemplaza_a_id FK NULL` (reenvío), `creado_en`.

**IntentoVerificacion**: lo que hizo la persona al abrir el enlace.
`id`, `token_id FK`, `rut_ok BOOL`, `latitud`, `longitud`, `precision_metros`, `distancia_metros` (Haversine en el servidor), `dentro_geocerca BOOL`, `intentos_faciales SMALLINT` (máximo 2), `biometria_ok BOOL NULL`, `iniciado_en`, `finalizado_en`, `ip`, `user_agent`.

**EventoSeguridad**: `id`, `token_id FK NULL`, `tipo` (REUSO_TOKEN, RUT_BLOQUEO, TOKEN_INEXISTENTE), `ip`, `user_agent`, `detalle JSON`, `creado_en`.

### notificaciones (OE2, flujo 2)

**EnvioNotificacion**: bitácora; cada intento es una fila.
`id`, `instancia_id FK`, `token_id FK`, `canal` (WHATSAPP, SMS, CORREO), `destino_enmascarado` (por ejemplo `+569****5678`), `numero_intento`, `estado` (EN_COLA, ENVIADO, ENTREGADO, LEIDO, FALLIDO), `id_externo` (ID del proveedor), `error`, `enviado_en`, `entregado_en NULL`, `actualizado_en`.

La cola de reintentos la maneja `django-q2` (tablas propias `django_q_*`).

### priorizacion (OE3, flujos 3 y 4)

**Clasificacion**: una por instancia; resultado del motor de reglas.
| Campo | Notas |
|---|---|
| id | |
| instancia_id | FK UQ |
| resultado | `VERIFICADO`, `ALERTA_GPS`, `ALERTA_BIOMETRIA`, `ALERTA_GPS_BIOMETRIA`, `ALERTA_TIEMPO`, `ALERTA_BAJA_CONFIANZA`, `ALERTA_SEGURIDAD` |
| prioridad | `ALTA`, `MEDIA`, `BAJA` |
| regla_codigo | por ejemplo `R-GEO-01` (evidencia del flujo 3) |
| regla_version | |
| detalle | JSON (entradas evaluadas) |
| reclasificada_por_id | FK NULL (revisión manual) |
| creado_en | |

**VisitaPresencial**: evidencia del flujo 4.
`id`, `persona_id FK`, `clasificacion_id FK NULL`, `funcionario_id FK`, `fecha_visita`, `resultado` (PRESENTE, AUSENTE, NO_UBICADO, OTRO), `observaciones`, `creado_en`.

### reportes (OE4)

**ChequeoDisponibilidad**: `id`, `url`, `codigo_http`, `latencia_ms`, `ok BOOL`, `creado_en IDX`.

Las métricas OE1–OE4 se calculan con consultas sobre las tablas anteriores; no se duplican datos.

## Reglas de clasificación (borrador para el Sprint 3)

| Código | Condición | Resultado | Prioridad |
|---|---|---|---|
| R-SEG-01 | Se intentó reutilizar el token | ALERTA_SEGURIDAD | ALTA |
| R-TMP-01 | La instancia venció sin verificación completa | ALERTA_TIEMPO | ALTA |
| R-GEO-01 | Distancia > radio y biometría OK | ALERTA_GPS | ALTA |
| R-MIX-01 | Distancia > radio y biometría fallida | ALERTA_GPS_BIOMETRIA | ALTA |
| R-BIO-01 | Dentro de la geocerca y biometría fallida (2 intentos) | ALERTA_BIOMETRIA | MEDIA |
| R-PRE-01 | Precisión GPS > umbral (por ejemplo, 100 m) | ALERTA_BAJA_CONFIANZA | MEDIA |
| R-EXP-01 | Token expirado y reenviado aún pendiente | (estado intermedio) | MEDIA |
| R-OK-01 | Dentro de la geocerca, biometría OK, dentro del horario | VERIFICADO | BAJA |

Las reglas se evalúan en orden; la primera que aplica define el resultado y queda guardada en `regla_codigo`.

## Diferencias con GeoTrack (y por qué)

| GeoTrack | SVR |
|---|---|
| `bio_ok` lo envía el navegador | `Comparacion.coincide` lo calcula el servidor |
| Imágenes base64 en `LONGTEXT` | `ImagenCifrada` con ruta a un archivo Fernet |
| Token en claro en la BD | `token_hash` SHA-256 |
| `intentos_rut` en tabla aparte | campos en `Token` |
| Resultado devuelto al navegador | el navegador solo recibe «Proceso completado» |
| Sin bitácora de envíos ni de reglas | `EnvioNotificacion` y `Clasificacion.regla_codigo` |
| Domicilio dentro de `usuarios` | `Domicilio` con historial y radio por persona |
