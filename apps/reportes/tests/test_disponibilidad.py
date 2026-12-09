"""P-02: monitor de disponibilidad del piloto."""
from datetime import timedelta
from unittest import mock

import pytest
import requests
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from django_q.models import Schedule

from apps.reportes import disponibilidad
from apps.reportes.models import ChequeoDisponibilidad

pytestmark = pytest.mark.django_db

T0 = timezone.make_aware(timezone.datetime(2026, 12, 10, 12, 0))


def chequeos(*pasos):
    """pasos = (minuto, ok); crea los chequeos con su hora exacta."""
    for minuto, ok in pasos:
        c = ChequeoDisponibilidad.objects.create(url="https://x/salud/", ok=ok, latencia_ms=100,
                                                 error="" if ok else "Timeout")
        ChequeoDisponibilidad.objects.filter(pk=c.pk).update(
            creado_en=T0 + timedelta(minutes=minuto))


def test_chequear_registra_la_respuesta(settings):
    settings.SITIO_URL = "https://prueba.trycloudflare.com/"
    respuesta = mock.Mock(status_code=200)
    respuesta.json.return_value = {"estado": "ok"}
    with mock.patch.object(disponibilidad.requests, "get", return_value=respuesta) as get:
        c = disponibilidad.chequear()
    assert get.call_args.args[0] == "https://prueba.trycloudflare.com/salud/"
    assert (c.ok, c.codigo_http, c.error) == (True, 200, "")


def test_chequear_registra_la_falla(settings):
    with mock.patch.object(disponibilidad.requests, "get", side_effect=requests.Timeout):
        c = disponibilidad.chequear()
    assert (c.ok, c.codigo_http, c.error) == (False, None, "Timeout")
    respuesta = mock.Mock(status_code=503)
    respuesta.json.return_value = {"estado": "error"}
    with mock.patch.object(disponibilidad.requests, "get", return_value=respuesta):
        c = disponibilidad.chequear()
    assert (c.ok, c.codigo_http, c.error) == (False, 503, "HTTP 503")


def test_todo_bien_es_cien_por_ciento():
    chequeos(*[(m, True) for m in range(61)])
    r = disponibilidad.resumir(hasta=T0 + timedelta(minutes=60))
    assert r.porcentaje == 100 and r.cumple and not r.incidentes
    assert r.chequeos == 61 and r.horas_total == 1


def test_falla_y_hueco_sin_chequeos_cuentan_como_no_disponible():
    # 0-10 bien; 10-13 el sitio falla; 13 bien; 13-34 nadie chequea (equipo apagado); 34-60 bien
    pasos = [(m, True) for m in range(10)] + [(10, False), (11, False), (12, False), (13, True)]
    pasos += [(m, True) for m in range(34, 61)]
    chequeos(*pasos)
    r = disponibilidad.resumir(hasta=T0 + timedelta(minutes=60))
    # No disponible: 3 min de falla + (21 min sin chequeos - 2 min de tolerancia) = 22 min
    assert r.minutos_no_disponible == pytest.approx(22)
    assert r.porcentaje == pytest.approx(100 * 38 / 60)
    assert not r.cumple
    causas = [i.causa for i in r.incidentes]
    assert causas == [disponibilidad.SIN_CHEQUEOS, "El sitio no respondió bien (Timeout)"]
    assert [round(i.minutos) for i in r.incidentes] == [19, 3]


def test_reparte_por_dia_local():
    # Desde las 23:00 hasta las 01:00 del día siguiente (hora de Chile), sin caídas
    inicio = timezone.make_aware(timezone.datetime(2026, 12, 10, 23, 0))
    for m in range(121):
        c = ChequeoDisponibilidad.objects.create(url="x", ok=True)
        ChequeoDisponibilidad.objects.filter(pk=c.pk).update(
            creado_en=inicio + timedelta(minutes=m))
    r = disponibilidad.resumir(hasta=inicio + timedelta(minutes=120))
    assert [(str(f), p, m) for f, p, m in r.dias] == [("2026-12-10", 100, 0), ("2026-12-11", 100, 0)]


def test_sin_chequeos_no_hay_porcentaje():
    r = disponibilidad.resumir()
    assert r.porcentaje is None and r.cumple is None


def test_pantalla_solo_para_superusuario(client, admin_casos, carabinero, django_user_model):
    chequeos((0, True), (1, True))
    url = reverse("reportes:disponibilidad")
    for usuario in (admin_casos, carabinero):
        client.force_login(usuario)
        assert client.get(url).status_code == 403
        assert url not in client.get(reverse("core:inicio")).content.decode()  # ni en el menú
    jefa = django_user_model.objects.create_superuser(username="jefa", email="jefa@svr.test",
                                                      password=None)
    client.force_login(jefa)
    assert "Disponibilidad del sistema" in client.get(url).content.decode()
    assert url in client.get(reverse("core:inicio")).content.decode()
    client.logout()
    assert client.get(url).status_code == 302


def test_programar_tareas_incluye_el_monitor():
    call_command("programar_tareas", verbosity=0)
    call_command("programar_tareas", verbosity=0)
    tarea = Schedule.objects.get(name="svr-monitor-disponibilidad")
    assert tarea.func == "apps.reportes.disponibilidad.chequear" and tarea.minutes == 1


def test_hasta_limita_el_periodo():
    # Día 10: chequeos hasta las 12:30 y luego el equipo se apaga; el día 11 no se pide
    chequeos(*[(m, True) for m in range(31)])
    hasta = timezone.make_aware(timezone.datetime(2026, 12, 11))
    r = disponibilidad.resumir(desde=T0 - timedelta(hours=12), hasta=hasta)
    assert r.hasta == hasta and [str(f) for f, _, _ in r.dias] == ["2026-12-10"]
    # De 12:30 a medianoche sin chequeos (menos 2 min de tolerancia) cuenta como caído
    assert r.minutos_no_disponible == pytest.approx(11 * 60 + 28)


def test_filtro_hasta_en_la_pantalla(client, django_user_model):
    chequeos((0, True), (1, True))
    jefa = django_user_model.objects.create_superuser(username="jefa", email="jefa@svr.test",
                                                      password=None)
    client.force_login(jefa)
    pagina = client.get(reverse("reportes:disponibilidad"),
                        {"desde": "2026-12-01", "hasta": "2026-12-05"})
    assert pagina.status_code == 200
    assert 'value="2026-12-05"' in pagina.content.decode()
    assert pagina.context["r"].chequeos == 0  # los chequeos son del 10-12, fuera del período
