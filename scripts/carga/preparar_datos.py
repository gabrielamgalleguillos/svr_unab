r"""QA-02: datos ficticios para la prueba de carga. Solo corre sobre test_svr_db.

Crea N personas activas con su domicilio y un enrolamiento aprobado (con una selfie generada, no un
rostro real), y una instancia de control abierta con su enlace para cada una. Escribe los enlaces
(valores en claro, solo de esta base de prueba) en el JSON que indique SVR_CARGA_SALIDA.

Uso (PowerShell, desde la raíz del proyecto):
  $env:DB_NAME="test_svr_db"; $env:SVR_CARGA_N="600"; $env:SVR_CARGA_SALIDA="C:\ruta\tokens.json"
  .venv\Scripts\python.exe manage.py shell -c "exec(open('scripts/carga/preparar_datos.py', encoding='utf-8').read())"
"""
import io
import json
import os
from datetime import date, time

from django.conf import settings
from django.db import transaction
from PIL import Image

from apps.biometria.models import Enrolamiento, ImagenCifrada
from apps.core import cifrado
from apps.core.models import Usuario
from apps.core.run import calcular_dv
from apps.personas.models import Domicilio, PersonaControlada
from apps.verificacion import servicios, tokens
from apps.verificacion.models import InstanciaControl

assert settings.DATABASES["default"]["NAME"] == "test_svr_db", "Solo se ejecuta sobre test_svr_db"
N = int(os.environ.get("SVR_CARGA_N", "600"))
SALIDA = os.environ["SVR_CARGA_SALIDA"]

imagen = io.BytesIO()
Image.new("RGB", (480, 640), (180, 140, 120)).save(imagen, "JPEG")
admin = Usuario.objects.filter(email="carga@svr.test").first() or Usuario.objects.create_user(
    username="carga", email="carga@svr.test", password=None, nombre_completo="CARGA (FICTICIO)")

valores = []
with transaction.atomic():
    for i in range(N):
        cuerpo = str(30_000_000 + i)
        persona = PersonaControlada.objects.create(
            run=f"{cuerpo}-{calcular_dv(cuerpo)}", nombres="PERSONA", apellidos=f"CARGA {i}",
            telefono="+56900000000", estado=PersonaControlada.Estado.ACTIVA,
            tipo_pena="RECLUSION_NOCTURNA", hora_inicio_control=time(22, 0),
            hora_fin_control=time(6, 0), fecha_inicio_pena=date(2026, 11, 1),
            fecha_fin_pena=date(2027, 11, 1), creado_por=admin)
        Domicilio.objects.create(persona=persona, direccion_texto=f"CALLE FICTICIA {i}",
                                 comuna="SANTIAGO", latitud=-33.45, longitud=-70.66,
                                 radio_metros=100, fuente_geocodificacion="MANUAL",
                                 precision_geocodificacion="ALTA", creado_por=admin)
        enrolamiento = Enrolamiento.objects.create(persona=persona, vigente=True,
                                                   estado=Enrolamiento.Estado.APROBADO)
        archivo = cifrado.guardar_cifrado(imagen.getvalue(), f"enrolamiento/{persona.pk}")
        ImagenCifrada.objects.create(tipo=ImagenCifrada.Tipo.SELFIE_ENROLAMIENTO,
                                     ruta_archivo=archivo.ruta_relativa, sha256=archivo.sha256,
                                     tamano_bytes=archivo.tamano_bytes, enrolamiento=enrolamiento)
        instancia = servicios.crear_instancia(persona, InstanciaControl.Tipo.MANUAL)
        _, valor = tokens.reemplazar(instancia)
        valores.append({"token": valor, "run": f"{cuerpo}-{calcular_dv(cuerpo)}"})

with open(SALIDA, "w", encoding="utf-8") as f:
    json.dump(valores, f)
print(f"{N} personas ficticias con su enlace abierto; enlaces en {SALIDA}")
