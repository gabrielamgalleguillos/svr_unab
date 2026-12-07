# QA-04: pauta de la prueba de usabilidad del enrolamiento

- **Criterio de aceptación (backlog):** pruebas con 3 a 5 personas; tiempo medido y hallazgos corregidos.
- **Quién la hace:** Gabriela, con personas que acepten participar (pueden ser las mismas del piloto).
- **Duración por persona:** unos 15 minutos.
- **Registro:** `docs/qa-usabilidad_registro.xlsx`. La planilla calcula sola el puntaje SUS y los promedios.

## Evaluación experta previa (07-12-2026)

Antes de la prueba con personas, Claude recorrió el enrolamiento y la verificación en un celular simulado (375 × 812). Usó datos ficticios en la base de prueba y revisó el código de las pantallas. Dejó 8 hallazgos en la hoja «Hallazgos» de la planilla: 2 de gravedad alta, 2 media y 4 baja.

- **Alta:**
  - un RUN con el dígito verificador incorrecto gasta uno de los 3 intentos;
  - si se niega la cámara en la selfie, no hay forma de reintentar.
- **Media:**
  - el texto del respaldo de la cédula no corresponde;
  - el consentimiento está en una caja con desplazamiento que no se nota.

**Corregidos (07-12-2026): los 2 de gravedad alta.**

- **RUN mal escrito:**
  - el celular no lo envía;
  - el servidor lo rechaza sin contar el intento;
  - el mensaje usa el singular correcto («Le queda 1 intento»).
- **Cámara bloqueada en la selfie:**
  - explica cómo dar el permiso;
  - ofrece el botón «Reintentar», tanto en el enrolamiento como en la verificación.
- **Cómo se comprobó:**
  - pruebas automatizadas en `test_enrolamiento.py` y `test_verificacion.py`;
  - recorrido en el celular simulado.

Los hallazgos de gravedad media y baja quedan pendientes.

No se pudo probar con la cámara ni el GPS reales, porque el navegador de prueba los bloquea. Tampoco se usaron fotos de rostros. Esta evaluación **no reemplaza** la prueba con 3 a 5 personas: la hoja «Registro» (tiempos, SUS y comentarios) queda para los participantes reales.

## Antes de empezar

1. **Consentimiento versión 1.1:** ya indica el correo para ejercer los derechos (D1 de `qa-dpia.md`, resuelto). Los participantes son personas reales y lo aceptan antes de enrolarse.
2. **Sistema en marcha:** el túnel debe estar abierto (`scripts\tunel.ps1`) y el sistema reiniciado con los cambios de la etapa de calidad.
3. **Registro de cada participante:** se ingresa con **datos ficticios**, salvo el teléfono si se le enviará el enlace por WhatsApp o SMS.
4. **Enlace de enrolamiento:** se genera para cada participante.
5. **Sin ayuda:** no se le explica cómo usar la pantalla. Solo se le dice: «Le llegó este enlace; haga lo que le pide».

## Tareas

| # | Tarea | Qué observar |
|---|---|---|
| T1 | Enrolarse desde su propio celular: consentimiento, RUN, foto de la cédula y selfie | ¿Entiende cada paso? ¿Dónde duda? ¿Necesita ayuda? ¿Cuántos intentos le toma la foto de la cédula? |
| T2 | Verificar su ubicación con un control que Gabriela le lanza (Lanzar control → «Una persona») | ¿Acepta el permiso de ubicación y de cámara? ¿Entiende que terminó? |

Mientras la persona trabaja, Gabriela anota en la planilla:

- **Completó sin ayuda:** sí o no.
- **Errores y dudas:** con el paso en que ocurrieron.
- **Comentarios:** lo que la persona diga en voz alta.

## Medición del tiempo

El sistema mide solo el tiempo de enrolamiento, desde que la persona acepta el consentimiento hasta que termina la comparación. Es la métrica del OE1, con una meta de 5 minutos o menos. Para verlo:

```powershell
.venv\Scripts\python.exe manage.py shell -c "from apps.biometria.models import Enrolamiento as E; [print(e.persona.run, e.estado, e.duracion_segundos) for e in E.objects.order_by('pk')]"
```

## Cuestionario SUS (al terminar)

La persona responde cada frase de 1 (muy en desacuerdo) a 5 (muy de acuerdo). Es la escala SUS (*System Usability Scale*) de Brooke (1996). La planilla calcula el puntaje de 0 a 100; un puntaje sobre 68 se considera sobre el promedio.

1. Creo que me gustaría usar este sistema con frecuencia.
2. Encontré el sistema innecesariamente complejo.
3. Pensé que el sistema era fácil de usar.
4. Creo que necesitaría ayuda de una persona técnica para poder usar este sistema.
5. Encontré que las distintas funciones del sistema estaban bien integradas.
6. Pensé que había demasiada inconsistencia en este sistema.
7. Imagino que la mayoría de las personas aprendería a usar este sistema muy rápidamente.
8. Encontré el sistema muy engorroso de usar.
9. Me sentí muy seguro(a) usando el sistema.
10. Necesité aprender muchas cosas antes de poder usar este sistema.

Al final, una pregunta abierta: «¿Qué fue lo más difícil?»

## Después

1. Resumir los hallazgos en la hoja «Hallazgos» de la planilla, con su gravedad (alta, media o baja) y la corrección propuesta.
2. Corregir los hallazgos de gravedad alta antes del piloto. Claude puede ayudar con las correcciones.
3. **Eliminar las imágenes de las personas que no sigan en el piloto:**
   ```powershell
   .venv\Scripts\python.exe manage.py suprimir_biometria --run <RUN> --motivo "Término de la prueba de usabilidad" --confirmar
   ```
