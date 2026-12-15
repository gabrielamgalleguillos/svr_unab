"""Sprint 2: cadena de canales, bitácora y tasa de entrega (S2-07 y S2-10).
Los proveedores están simulados: no sale ningún mensaje real."""
from datetime import timedelta
from unittest import mock

import pytest
import requests
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from apps.notificaciones import canales, servicios
from apps.notificaciones.models import EnvioNotificacion as Envio
from apps.personas.models import PersonaControlada
from apps.verificacion import servicios as verificacion
from apps.verificacion import tareas, tokens
from apps.verificacion.models import InstanciaControl

Resultado = canales.ResultadoEnvio
OK = Resultado(True, "ENVIADO", "id-1")
FALLA = Resultado(False, "FALLIDO", error="HTTP 500")


@pytest.fixture(autouse=True)
def configuracion(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.WHATSAPP_URL = "http://wa.test"
    settings.WHATSAPP_API_KEY = "clave"
    settings.SMS_URL = "http://sms.test"
    settings.SMS_USUARIO = "u"
    settings.SMS_CLAVE = "c"


@pytest.fixture
def persona(datos_persona):
    hoy = timezone.localdate()
    return PersonaControlada.objects.create(
        **{**datos_persona, "estado": "ACTIVA", "email": "persona@svr.test",
           "telefono": "+56912345678", "fecha_inicio_pena": hoy - timedelta(days=1),
           "fecha_fin_pena": hoy + timedelta(days=30)})


@pytest.fixture
def instancia(persona):
    return verificacion.crear_instancia(persona, InstanciaControl.Tipo.MANUAL)


@pytest.fixture
def token(instancia):
    return tokens.reemplazar(instancia)[0]


def proveedores(**resultados):
    """Simula cada canal con el resultado indicado (WHATSAPP=..., SMS=..., CORREO=...)."""
    simulados = {c: mock.Mock(**{"enviar.return_value": r}) for c, r in resultados.items()}
    return mock.patch.object(canales, "obtener", side_effect=lambda c: simulados.get(c)), simulados


# --- S2-07: cadena ---------------------------------------------------------------------

def test_se_detiene_en_el_primer_canal_que_acepta(instancia, token):
    parche, sim = proveedores(WHATSAPP=OK, SMS=OK, CORREO=OK)
    with parche:
        assert servicios.enviar_enlace(instancia, token, "hola") is True
    sim["SMS"].enviar.assert_not_called()
    assert list(instancia.envios.values_list("canal", "estado")) == [("WHATSAPP", "ENVIADO")]


def test_si_un_canal_falla_pasa_al_siguiente_y_registra_cada_intento(instancia, token):
    parche, sim = proveedores(WHATSAPP=FALLA, SMS=FALLA, CORREO=OK)
    with parche:
        assert servicios.enviar_enlace(instancia, token, "hola") is True
    filas = list(instancia.envios.order_by("pk").values_list("canal", "estado", "numero_intento"))
    assert filas == [("WHATSAPP", "FALLIDO", 1), ("SMS", "FALLIDO", 1), ("CORREO", "ENVIADO", 1)]
    assert instancia.envios.get(canal="SMS").error == "HTTP 500"
    assert all(e.enviado_en for e in instancia.envios.all())


def test_todos_fallan(instancia, token):
    parche, _ = proveedores(WHATSAPP=FALLA, SMS=FALLA, CORREO=FALLA)
    with parche:
        assert servicios.enviar_enlace(instancia, token, "hola") is False
    assert instancia.envios.count() == 3


def test_canal_preferido_primero_y_sin_correo_se_omite(persona):
    persona.canal_preferido = "SMS"
    assert [c for c, _ in servicios.destinos(persona)] == ["SMS", "WHATSAPP", "CORREO"]
    persona.email = ""
    assert [c for c, _ in servicios.destinos(persona)] == ["SMS", "WHATSAPP"]


def test_canal_sin_configurar_se_registra_como_fallido(instancia, token, settings):
    settings.WHATSAPP_URL = ""
    settings.SMS_URL = ""
    assert servicios.enviar_enlace(instancia, token, "hola") is True
    assert instancia.envios.get(canal="WHATSAPP").error == "Canal sin configurar"
    assert len(mail.outbox) == 1


def test_bitacora_enmascara_el_destino(instancia, token, settings):
    settings.WHATSAPP_URL = ""
    settings.SMS_URL = ""
    servicios.enviar_enlace(instancia, token, "hola")
    filas = dict(instancia.envios.values_list("canal", "destino_enmascarado"))
    assert filas["WHATSAPP"] == "+569****5678"
    assert filas["CORREO"] == "p***@svr.test"


def test_reintento_numera_y_emite_token_nuevo(instancia):
    parche, _ = proveedores(WHATSAPP=FALLA, SMS=FALLA, CORREO=FALLA)
    with parche:
        tareas.notificar(instancia.pk)
        tareas.notificar(instancia.pk)
    assert instancia.tokens.count() == 2
    assert instancia.tokens.filter(estado="ACTIVO").count() == 1
    assert instancia.envios.filter(canal="SMS").order_by("pk").last().numero_intento == 2


def test_reintento_automatico_si_todos_fallaron(instancia):
    parche, _ = proveedores(WHATSAPP=FALLA, SMS=FALLA, CORREO=FALLA)
    with parche:
        tareas.notificar(instancia.pk)
    with mock.patch.object(tareas, "encolar_notificacion") as cola:
        assert tareas.reenviar_pendientes() == 0  # aún no pasan los 10 minutos
        instancia.envios.update(actualizado_en=timezone.now() - timedelta(minutes=11))
        assert tareas.reenviar_pendientes() == 1
    cola.assert_called_once()


def test_no_reenvia_si_un_envio_salio_bien(instancia):
    parche, _ = proveedores(WHATSAPP=OK)
    with parche:
        tareas.notificar(instancia.pk)
    instancia.envios.update(actualizado_en=timezone.now() - timedelta(minutes=11))
    with mock.patch.object(tareas, "encolar_notificacion") as cola:
        assert tareas.reenviar_pendientes() == 0
    cola.assert_not_called()


def test_tarea_perdida_se_recupera(instancia):
    """Si la instancia nunca se notificó (se cayó el procesador), se vuelve a encolar."""
    InstanciaControl.objects.filter(pk=instancia.pk).update(
        creado_en=timezone.now() - timedelta(minutes=11))
    with mock.patch.object(tareas, "encolar_notificacion") as cola:
        assert tareas.reenviar_pendientes() == 1
    cola.assert_called_once()


# --- Proveedores -----------------------------------------------------------------------

def respuesta(estado=200, json=None):
    r = mock.Mock(status_code=estado, content=b"x")
    r.json.return_value = json or {}
    return r


def test_whatsapp_envia_y_lee_el_id():
    canal = canales.WhatsAppEvolution("http://wa.test/", "clave", "svr")
    with mock.patch.object(requests, "post", return_value=respuesta(json={"key": {"id": "A1"}})) as p:
        r = canal.enviar("+56912345678", "hola")
    assert (r.ok, r.estado, r.id_externo) == (True, "ENVIADO", "A1")
    assert p.call_args.args[0] == "http://wa.test/message/sendText/svr"
    assert p.call_args.kwargs["json"]["number"] == "56912345678"
    assert p.call_args.kwargs["timeout"]


def test_whatsapp_caido_o_con_error_devuelve_fallido():
    canal = canales.WhatsAppEvolution("http://wa.test", "clave", "svr")
    with mock.patch.object(requests, "post", side_effect=requests.ConnectionError("clave secreta")):
        r = canal.enviar("+56912345678", "hola")
    assert r.estado == "FALLIDO" and "secreta" not in r.error
    with mock.patch.object(requests, "post", return_value=respuesta(401)):
        assert canal.enviar("+56912345678", "hola").error == "HTTP 401"


def _mensajes(id_externo, *estados):
    return {"messages": {"records": [{"key": {"id": id_externo},
                                      "MessageUpdate": [{"status": s} for s in estados]}]}}


@pytest.mark.parametrize("historial,esperado", [
    (["SERVER_ACK", "DELIVERY_ACK"], "ENTREGADO"),
    (["DELIVERY_ACK", "SERVER_ACK", "READ"], "LEIDO"),
    (["SERVER_ACK"], "ENVIADO"),
    (["SERVER_ACK", "ERROR", "DELIVERY_ACK"], "ENTREGADO"),
    (["ERROR"], "FALLIDO"),
    (["RARO"], None),
    ([], None),
])
def test_whatsapp_estado_segun_historial_del_mensaje(historial, esperado):
    canal = canales.WhatsAppEvolution("http://wa.test", "clave", "svr")
    with mock.patch.object(requests, "post", return_value=respuesta(json=_mensajes("A1", *historial))) as p:
        assert canal.consultar_estado("A1") == esperado
    assert p.call_args.args[0] == "http://wa.test/chat/findMessages/svr"
    assert p.call_args.kwargs["json"] == {"where": {"key": {"id": "A1"}}}


def test_whatsapp_estado_ignora_otros_mensajes():
    # Si el proveedor devolviera otro mensaje, no se toma su estado
    canal = canales.WhatsAppEvolution("http://wa.test", "clave", "svr")
    with mock.patch.object(requests, "post", return_value=respuesta(json=_mensajes("OTRO", "READ"))):
        assert canal.consultar_estado("A1") is None


def test_sms_envia_y_consulta_estado():
    canal = canales.SmsGatewayAndroid("http://sms.test", "u", "c")
    with mock.patch.object(requests, "post", return_value=respuesta(json={"id": "S1"})):
        r = canal.enviar("+56912345678", "hola")
    assert (r.ok, r.estado, r.id_externo) == (True, "EN_COLA", "S1")
    with mock.patch.object(requests, "get", return_value=respuesta(json={"state": "Delivered"})):
        assert canal.consultar_estado("S1") == "ENTREGADO"


def test_correo_caido_devuelve_fallido():
    with mock.patch("django.core.mail.EmailMessage.send", side_effect=ConnectionRefusedError):
        assert canales.CorreoSMTP().enviar("a@svr.test", "hola").estado == "FALLIDO"


def test_actualizar_estado_marca_la_entrega(instancia, token):
    envio = Envio.objects.create(instancia=instancia, token=token, canal="WHATSAPP",
                                 destino_enmascarado="x", estado="ENVIADO", id_externo="A1")
    with mock.patch.object(requests, "post",
                           return_value=respuesta(json=_mensajes("A1", "SERVER_ACK", "DELIVERY_ACK"))):
        tareas.actualizar_estados()
    envio.refresh_from_db()
    assert envio.estado == "ENTREGADO" and envio.entregado_en


# --- S2-10: tasa -----------------------------------------------------------------------

def _envio(instancia, token, canal, estado):
    Envio.objects.create(instancia=instancia, token=token, canal=canal, destino_enmascarado="x",
                         estado=estado, enviado_en=timezone.now())


def test_tasa_de_entrega(persona):
    casos = [[("WHATSAPP", "FALLIDO"), ("SMS", "ENTREGADO")],  # entregada, se cuenta una vez
             [("CORREO", "ENVIADO")],                          # SMTP aceptado: entregada
             [("WHATSAPP", "ENVIADO")],                        # aún en tránsito: no cuenta
             [("WHATSAPP", "FALLIDO")]]                        # no entregada
    for filas in casos:
        instancia = verificacion.crear_instancia(persona, "MANUAL")
        token = tokens.reemplazar(instancia)[0]
        for canal, estado in filas:
            _envio(instancia, token, canal, estado)
    verificacion.crear_instancia(persona, "MANUAL")  # sin envíos: no es notificada
    assert servicios.tasa_entrega(InstanciaControl.objects.all()) == {
        "notificadas": 4, "entregadas": 2, "tasa": 50.0}


def test_tasa_sin_envios(db):
    assert servicios.tasa_entrega(InstanciaControl.objects.all())["tasa"] is None


def test_pantalla_bitacora_hoy_y_periodo(client, carabinero, instancia, token):
    _envio(instancia, token, "CORREO", "ENVIADO")
    InstanciaControl.objects.filter(pk=instancia.pk).update(
        ventana_inicio=timezone.now() - timedelta(days=3))
    client.force_login(carabinero)
    hoy = client.get(reverse("verificacion:envios"))
    assert hoy.context["notificadas"] == 0
    todo = client.get(reverse("verificacion:envios"), {"periodo": "todo"})
    assert todo.context["notificadas"] == 1 and todo.context["tasa"] == 100.0
    assert todo.context["intentos"] == 1
    texto = todo.content.decode()
    assert "x" in texto and "persona@svr.test" not in texto and "+56912345678" not in texto


def test_admin_muestra_tasa_y_es_de_solo_lectura(client, django_user_model, instancia, token):
    _envio(instancia, token, "CORREO", "ENVIADO")
    client.force_login(django_user_model.objects.create_superuser(
        username="raiz", email="raiz@svr.test", password="Clave-Segura-2026"))
    r = client.get(reverse("admin:notificaciones_envionotificacion_changelist"))
    assert r.status_code == 200 and "Tasa de entrega" in r.content.decode()
    assert client.get(reverse("admin:notificaciones_envionotificacion_add")).status_code == 403
