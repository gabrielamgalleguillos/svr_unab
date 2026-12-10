"""P-03: tablero de métricas OE1 a OE4 (Tabla 4 del informe)."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.biometria.models import Enrolamiento
from apps.core.models import Consentimiento
from apps.notificaciones.models import EnvioNotificacion
from apps.priorizacion.tests.test_priorizacion import caso, crear_persona
from apps.reportes import metricas
from apps.verificacion.models import IntentoVerificacion

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def almacen(settings, tmp_path):
    settings.BIOMETRIA_ROOT = tmp_path


def enrolar(persona, segundos=120):
    ahora = timezone.now()
    Enrolamiento.objects.create(persona=persona, estado=Enrolamiento.Estado.APROBADO, vigente=True,
                                iniciado_en=ahora - timedelta(seconds=segundos),
                                finalizado_en=ahora, duracion_segundos=segundos)
    Consentimiento.objects.create(persona=persona, version_texto="1.1", hash_texto="0" * 64)


def notificar(instancia, estado=EnvioNotificacion.Estado.ENVIADO):
    EnvioNotificacion.objects.create(instancia=instancia, token=instancia.tokens.first(),
                                     canal=EnvioNotificacion.Canal.WHATSAPP,
                                     destino_enmascarado="+569****0000", estado=estado)


def por_nombre(desde=None, hasta=None):
    hoy = timezone.localdate()
    return {m.nombre: m for m in metricas.calcular(desde or hoy, hasta or hoy)}


def test_metricas_del_piloto(datos_persona, admin_casos):
    a = crear_persona(datos_persona, admin_casos, 0)
    b = crear_persona(datos_persona, admin_casos, 1)
    enrolar(a, 100)
    enrolar(b, 200)
    notificar(caso(a))                                   # lo abrió: entregado aunque WhatsApp no confirme
    notificar(caso(b, precision=500, bio=False))         # GPS impreciso y rostro no confirmado
    m = por_nombre()

    assert m["Tiempo promedio de enrolamiento"].valor == 150
    assert m["Tiempo promedio de enrolamiento"].cumple
    assert m["Tasa de verificación biométrica exitosa"].valor == 50
    assert m["Tasa de verificación biométrica exitosa"].cumple is False
    assert m["Verificaciones con ubicación válida"].valor == 50
    entrega = m["Notificación entregada por algún canal"]
    assert entrega.valor == 100 and entrega.cumple
    assert "0 confirmados por el proveedor, 2 con el enlace abierto" in entrega.detalle
    assert m["Usuarios en el piloto"].valor == 2 and m["Usuarios en el piloto"].cumple is False
    assert m["Disponibilidad del sistema"].valor is None  # sin chequeos


def test_mensaje_sin_abrir_ni_confirmar_no_cuenta_como_entregado(datos_persona, admin_casos):
    a = crear_persona(datos_persona, admin_casos, 0)
    notificar(caso(a, abierta=True))
    assert por_nombre()["Notificación entregada por algún canal"].valor == 0
    notificar(caso(a, abierta=True), EnvioNotificacion.Estado.ENTREGADO)
    assert por_nombre()["Notificación entregada por algún canal"].valor == 50


def test_ubicacion_valida_se_mantiene_tras_suprimir_la_ubicacion_exacta(datos_persona,
                                                                       admin_casos):
    a = crear_persona(datos_persona, admin_casos, 0)
    caso(a)                                  # 10 m: válida
    caso(a, precision=500)                   # imprecisa
    caso(a, abierta=True)                    # sin verificación: no cuenta
    nombre = "Verificaciones con ubicación válida"
    antes = por_nombre()[nombre]
    # lo que hace suprimir_biometria (QA-06): borra coordenadas y precisión, deja la distancia
    IntentoVerificacion.objects.update(latitud=None, longitud=None, precision_metros=None)
    despues = por_nombre()[nombre]
    assert antes.valor == despues.valor == 50
    assert despues.detalle == "1 de 2"


def test_ubicacion_no_capturada_no_es_valida(datos_persona, admin_casos):
    a = crear_persona(datos_persona, admin_casos, 0)
    caso(a)
    IntentoVerificacion.objects.update(latitud=None, longitud=None, precision_metros=None,
                                       distancia_metros=None)
    assert por_nombre()["Verificaciones con ubicación válida"].valor == 0


def test_usuarios_cuentan_solo_si_tuvieron_control_en_el_periodo(datos_persona, admin_casos):
    a = crear_persona(datos_persona, admin_casos, 0)
    enrolar(a)
    assert por_nombre()["Usuarios en el piloto"].valor == 0  # enrolada, pero sin controles
    caso(a)
    assert por_nombre()["Usuarios en el piloto"].valor == 1
    ayer = timezone.localdate() - timedelta(days=1)
    assert por_nombre(ayer, ayer)["Usuarios en el piloto"].valor == 0


def test_pantalla_y_csv_solo_para_superusuario(client, admin_casos, carabinero,
                                               django_user_model):
    url = reverse("reportes:metricas")
    for usuario in (admin_casos, carabinero):
        client.force_login(usuario)
        assert client.get(url).status_code == 403
    jefa = django_user_model.objects.create_superuser(username="jefa", email="jefa@svr.test",
                                                      password=None)
    client.force_login(jefa)
    pagina = client.get(url, {"desde": "2026-12-11", "hasta": "2026-12-13"})
    assert pagina.status_code == 200 and "Del 11-12-2026 al 13-12-2026" in pagina.content.decode()
    csv = client.get(url, {"desde": "2026-12-11", "hasta": "2026-12-13", "formato": "csv"})
    texto = csv.content.decode("utf-8-sig")
    assert csv["Content-Disposition"].endswith('metricas_20261211_20261213.csv"')
    assert texto.splitlines()[0].startswith("Objetivo;Métrica;Valor")
    assert len(texto.splitlines()) == 8  # encabezado + 7 métricas
