"""Sprint 2: flujo público, tokens, geocerca, ventanas y lanzamiento de controles.
Con DeepFace y los proveedores simulados; sin imágenes reales ni datos personales."""
import datetime
import io
import json
from datetime import timedelta
from unittest import mock

import pytest
from django.core import mail
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from django_q.models import Schedule
from PIL import Image

from apps.biometria import servicio
from apps.biometria.models import Comparacion, Enrolamiento, ImagenCifrada
from apps.core import cifrado
from apps.notificaciones.models import EnvioNotificacion
from apps.personas.models import Domicilio, PersonaControlada
from apps.priorizacion.models import Clasificacion
from apps.verificacion import flujo, servicios, tareas, tokens
from apps.verificacion.models import (EventoSeguridad, InstanciaControl, IntentoVerificacion,
                                      MuestraAleatoria, Token)

RUN = "11.111.111-1"
LAT, LON = -33.45, -70.66  # domicilio ficticio


def jpeg(tamano=(400, 500)):
    salida = io.BytesIO()
    Image.new("RGB", tamano, (200, 150, 120)).save(salida, "JPEG")
    return salida.getvalue()


def resultado(coincide):
    return servicio.Resultado(coincide=coincide, distancia=0.2 if coincide else 0.7, umbral=0.4,
                              antispoofing_real=True, antispoofing_puntaje=0.9, duracion_ms=600,
                              version_deepface="0.0.103")


@pytest.fixture(autouse=True)
def almacen(settings, tmp_path):
    settings.BIOMETRIA_ROOT = tmp_path
    settings.WHATSAPP_URL = ""
    settings.SMS_URL = ""
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"


def crear_persona(datos_persona, admin_casos, **cambios):
    hoy = timezone.localdate()
    datos = {**datos_persona, "estado": PersonaControlada.Estado.ACTIVA,
             "email": "persona@svr.test", "fecha_inicio_pena": hoy - timedelta(days=1),
             "fecha_fin_pena": hoy + timedelta(days=30), **cambios}
    persona = PersonaControlada.objects.create(**datos)
    Domicilio.objects.create(persona=persona, direccion_texto="CALLE FICTICIA 1", comuna="SANTIAGO",
                             latitud=LAT, longitud=LON, radio_metros=100,
                             fuente_geocodificacion="MANUAL", precision_geocodificacion="ALTA",
                             creado_por=admin_casos)
    return persona


@pytest.fixture
def persona(datos_persona, admin_casos):
    persona = crear_persona(datos_persona, admin_casos)
    enrolamiento = Enrolamiento.objects.create(persona=persona, vigente=True,
                                               estado=Enrolamiento.Estado.APROBADO)
    archivo = cifrado.guardar_cifrado(jpeg(), f"enrolamiento/{persona.pk}")
    ImagenCifrada.objects.create(tipo=ImagenCifrada.Tipo.SELFIE_ENROLAMIENTO,
                                 ruta_archivo=archivo.ruta_relativa, sha256=archivo.sha256,
                                 tamano_bytes=archivo.tamano_bytes, enrolamiento=enrolamiento)
    return persona


@pytest.fixture
def instancia(persona):
    return servicios.crear_instancia(persona, InstanciaControl.Tipo.MANUAL)


@pytest.fixture
def enlace(instancia):
    """(token, url base) de un enlace vigente."""
    token, valor = tokens.reemplazar(instancia)
    return token, reverse("verificacion:verificar", args=[valor])


@pytest.fixture
def sin_cola():
    with mock.patch.object(flujo, "encolar", side_effect=lambda i: flujo.procesar(i.pk)):
        yield


def pasar_run_y_gps(client, url, lat=LAT, lon=LON, precision=10):
    assert client.post(url + "run/", {"run": RUN}).status_code == 200
    r = client.post(url + "ubicacion/", {"latitud": lat, "longitud": lon, "precision": precision})
    assert r.status_code == 200
    return r


def subir_selfie(client, url):
    return client.post(url + "selfie/", {"selfie": io.BytesIO(jpeg())}, format="multipart")


# --- S2-01: tokens ---------------------------------------------------------------------

def test_solo_se_guarda_el_hash_y_expira_en_2_horas(instancia):
    token, valor = tokens.reemplazar(instancia)
    assert token.token_hash == tokens.hash_token(valor)
    assert not Token.objects.filter(token_hash=valor).exists()
    assert token.expira_en == instancia.ventana_inicio + timedelta(hours=2)
    assert instancia.ventana_fin == instancia.ventana_inicio + timedelta(hours=2, minutes=30)


def test_la_cola_recibe_solo_el_id_de_la_instancia(instancia):
    with mock.patch("django_q.tasks.async_task") as cola:
        tareas.encolar_notificacion(instancia)
    args = cola.call_args
    assert args.args == ("apps.verificacion.tareas.notificar", instancia.pk)
    assert not instancia.tokens.exists()


def test_el_mensaje_lleva_el_enlace_que_corresponde_al_hash(instancia, settings):
    settings.SITIO_URL = "https://svr.test"
    tareas.notificar(instancia.pk)
    cuerpo = mail.outbox[0].body
    valor = cuerpo.split("https://svr.test/verificar/")[1].split("/")[0]
    assert instancia.tokens.get().token_hash == tokens.hash_token(valor)
    assert valor not in json.dumps(list(EnvioNotificacion.objects.values("error", "id_externo")))


@pytest.mark.parametrize("inicio,fin,ahora,esperado", [
    (datetime.time(22, 0), datetime.time(6, 0), datetime.datetime(2026, 11, 6, 23, 0), 6),
    (datetime.time(22, 0), datetime.time(6, 0), datetime.datetime(2026, 11, 7, 2, 0), 6),
    (datetime.time(22, 0), datetime.time(6, 0), datetime.datetime(2026, 11, 6, 12, 0), None),
    (datetime.time(9, 0), datetime.time(18, 0), datetime.datetime(2026, 11, 6, 10, 0), 6),
    (datetime.time(9, 0), datetime.time(18, 0), datetime.datetime(2026, 11, 6, 19, 0), None),
])
def test_inicio_de_horario_incluso_si_cruza_la_medianoche(inicio, fin, ahora, esperado):
    persona = mock.Mock(hora_inicio_control=inicio, hora_fin_control=fin)
    r = tareas._inicio_de_horario(persona, ahora)
    assert (r.day if r else None) == esperado


def _horario_en_curso():
    ahora = timezone.localtime()
    inicio = (ahora - timedelta(minutes=5)).time()
    return dict(hora_inicio_control=inicio, hora_fin_control=(ahora + timedelta(hours=3)).time())


def test_control_diario_una_sola_vez_por_horario(datos_persona, admin_casos):
    crear_persona(datos_persona, admin_casos, **_horario_en_curso())
    with mock.patch.object(tareas, "encolar_notificacion") as cola:
        assert tareas.programar_diarias() == 1
        assert tareas.programar_diarias() == 0
    assert cola.call_count == 1
    assert InstanciaControl.objects.filter(tipo="DIARIA").count() == 1


def test_control_diario_omite_baja_y_pena_terminada(datos_persona, admin_casos):
    crear_persona(datos_persona, admin_casos, estado="BAJA", **_horario_en_curso())
    crear_persona(datos_persona, admin_casos, run="22.222.222-2",
                  fecha_fin_pena=timezone.localdate() - timedelta(days=1), **_horario_en_curso())
    with mock.patch.object(tareas, "encolar_notificacion"):
        assert tareas.programar_diarias() == 0


def test_comando_programar_tareas_es_idempotente(db):
    from django.core.management import call_command
    call_command("programar_tareas", verbosity=0)
    call_command("programar_tareas", verbosity=0)
    tarea = Schedule.objects.get(func="apps.verificacion.tareas.revisar")
    assert tarea.schedule_type == Schedule.MINUTES and tarea.minutes == 1


# --- S2-02: enlace y RUN ---------------------------------------------------------------

def test_flujo_abre_en_el_paso_del_run(client, enlace):
    _, url = enlace
    r = client.get(url)
    assert r.status_code == 200 and r.context["paso_inicial"] == "run"


def test_tres_run_incorrectos_bloquean_15_minutos(client, enlace):
    token, url = enlace
    assert client.post(url + "run/", {"run": "22.222.222-2"}).status_code == 400
    assert client.post(url + "run/", {"run": "22.222.222-2"}).status_code == 400
    assert client.post(url + "run/", {"run": "22.222.222-2"}).status_code == 403
    token.refresh_from_db()
    assert token.bloqueado_hasta > timezone.now() + timedelta(minutes=14)
    assert client.post(url + "run/", {"run": RUN}).status_code == 403
    assert client.get(url).status_code == 410


def test_run_mal_escrito_no_gasta_intentos(client, enlace):
    """QA-04: un error de tipeo (dígito verificador incorrecto) no debe bloquear el enlace."""
    token, url = enlace
    for _ in range(5):
        r = client.post(url + "run/", {"run": "22.222.222-3"})
        assert r.status_code == 400 and "dígito verificador" in r.json()["error"]
    token.refresh_from_db()
    assert token.intentos_run == 0 and token.bloqueado_hasta is None
    assert client.post(url + "run/", {"run": RUN}).status_code == 200


def test_run_correcto_inicia_la_instancia(client, enlace, instancia):
    _, url = enlace
    assert client.post(url + "run/", {"run": RUN}).json()["paso"] == "ubicacion"
    instancia.refresh_from_db()
    assert instancia.estado == "EN_CURSO"


def test_token_de_enrolamiento_no_sirve_para_verificar(client, persona):
    _, valor = tokens.emitir(persona, "ENROLAMIENTO", 24)
    assert client.get(reverse("verificacion:verificar", args=[valor])).status_code == 410


@pytest.mark.parametrize("paso", ["ubicacion/", "selfie/"])
def test_no_se_puede_saltar_el_run(client, enlace, paso):
    _, url = enlace
    assert client.post(url + paso, {"latitud": LAT, "longitud": LON, "precision": 5}).status_code == 403


# --- S2-03: ubicación ------------------------------------------------------------------

def test_haversine_contra_distancia_conocida():
    # 0,001° de latitud son 111,19 m
    assert servicios.distancia_metros(-33.45, -70.66, -33.451, -70.66) == pytest.approx(111.19, abs=0.1)


def test_dentro_de_la_geocerca(client, enlace):
    token, url = enlace
    pasar_run_y_gps(client, url)
    intento = token.intentos.get()
    assert intento.dentro_geocerca is True and intento.distancia_metros < 1
    assert not Clasificacion.objects.exists()


def test_fuera_de_la_geocerca(client, enlace):
    token, url = enlace
    pasar_run_y_gps(client, url, lat=LAT - 0.01)
    intento = token.intentos.get()
    assert intento.dentro_geocerca is False and intento.distancia_metros > 1000


def test_baja_precision_genera_alerta(client, enlace, instancia):
    _, url = enlace
    pasar_run_y_gps(client, url, precision=250)
    c = Clasificacion.objects.get(instancia=instancia)
    assert (c.resultado, c.regla_codigo, c.prioridad) == ("ALERTA_BAJA_CONFIANZA", "R-PRE-01", "MEDIA")


def test_la_ubicacion_no_se_puede_corregir(client, enlace):
    token, url = enlace
    pasar_run_y_gps(client, url, lat=LAT - 0.01)
    r = client.post(url + "ubicacion/", {"latitud": LAT, "longitud": LON, "precision": 5})
    assert r.status_code == 409
    assert token.intentos.get().dentro_geocerca is False


@pytest.mark.parametrize("lat,lon,precision", [("abc", LON, 5), (91, LON, 5), (LAT, 181, 5),
                                               (LAT, LON, -1), ("nan", LON, 5), (LAT, LON, "")])
def test_ubicacion_invalida(client, enlace, lat, lon, precision):
    token, url = enlace
    client.post(url + "run/", {"run": RUN})
    r = client.post(url + "ubicacion/", {"latitud": lat, "longitud": lon, "precision": precision})
    assert r.status_code == 400 and token.intentos.get().latitud is None


# --- S2-04: rostro ---------------------------------------------------------------------

def test_selfie_exige_ubicacion(client, enlace):
    _, url = enlace
    client.post(url + "run/", {"run": RUN})
    assert subir_selfie(client, url).status_code == 400


def test_coincide_a_la_primera(client, enlace, instancia, sin_cola):
    token, url = enlace
    pasar_run_y_gps(client, url)
    with mock.patch.object(servicio, "comparar", return_value=resultado(True)) as comparar:
        assert subir_selfie(client, url).status_code == 200
    # Se compara contra la selfie de enrolamiento con el detector de selfies
    assert comparar.call_args.kwargs["detectores_referencia"] == ["yunet"]
    c = Comparacion.objects.get()
    assert c.imagen_referencia.tipo == "SELFIE_ENROLAMIENTO" and c.imagen_sonda.tipo == "SELFIE_VERIFICACION"
    intento = token.intentos.get()
    instancia.refresh_from_db()
    token.refresh_from_db()
    assert intento.biometria_ok is True and intento.revision_manual is False
    assert instancia.estado == "COMPLETADA" and token.estado == "USADO"


def test_un_reintento_y_luego_revision_manual(client, enlace, instancia, sin_cola):
    token, url = enlace
    pasar_run_y_gps(client, url)
    with mock.patch.object(servicio, "comparar", return_value=resultado(False)):
        subir_selfie(client, url)
        assert client.get(url + "estado/").json() == {"estado": "REINTENTAR"}
        token.refresh_from_db()
        assert token.estado == "ACTIVO"
        subir_selfie(client, url)
    assert client.get(url + "estado/").json() == {"estado": "COMPLETADO"}
    intento = token.intentos.get()
    assert intento.intentos_faciales == 2 and intento.biometria_ok is False
    assert intento.revision_manual is True
    instancia.refresh_from_db()
    instancia.persona.refresh_from_db()
    assert instancia.estado == "COMPLETADA"
    assert instancia.persona.estado == "ACTIVA"  # sigue recibiendo controles (lo resuelve S3-06)


def test_reintento_exitoso(client, enlace, sin_cola):
    token, url = enlace
    pasar_run_y_gps(client, url)
    with mock.patch.object(servicio, "comparar", side_effect=[resultado(False), resultado(True)]):
        subir_selfie(client, url)
        subir_selfie(client, url)
    intento = token.intentos.get()
    assert intento.biometria_ok is True and intento.revision_manual is False


def test_sin_enrolamiento_vigente_pasa_a_revision(client, enlace, persona, sin_cola):
    token, url = enlace
    Enrolamiento.objects.filter(persona=persona).update(vigente=False)
    pasar_run_y_gps(client, url)
    with mock.patch.object(servicio, "comparar") as comparar:
        subir_selfie(client, url)
    comparar.assert_not_called()
    assert token.intentos.get().revision_manual is True


def test_falla_interna_cuenta_como_intento_fallido(client, enlace, sin_cola):
    token, url = enlace
    pasar_run_y_gps(client, url)
    with mock.patch.object(servicio, "comparar", side_effect=RuntimeError):
        subir_selfie(client, url)
    assert token.intentos.get().intentos_faciales == 1
    assert Comparacion.objects.get().error == "Error interno al comparar."


def test_selfie_queda_cifrada_y_foto_invalida_se_rechaza(client, enlace, tmp_path):
    token, url = enlace
    pasar_run_y_gps(client, url)
    r = client.post(url + "selfie/", {"selfie": io.BytesIO(b"no es imagen")}, format="multipart")
    assert r.status_code == 400
    with mock.patch.object(flujo, "encolar"):
        assert subir_selfie(client, url).json() == {"estado": "PROCESANDO"}
    imagen = ImagenCifrada.objects.get(tipo="SELFIE_VERIFICACION")
    assert imagen.intento == token.intentos.get()
    assert not (tmp_path / imagen.ruta_archivo).read_bytes().startswith(b"\xff\xd8")
    assert subir_selfie(client, url).status_code == 409  # ya está procesando


# --- S2-05: la persona no conoce el resultado ------------------------------------------

@pytest.mark.parametrize("coincide,lat", [(True, LAT), (False, LAT - 0.01)])
def test_ninguna_respuesta_publica_revela_el_resultado(client, enlace, sin_cola, coincide, lat):
    _, url = enlace
    respuestas = [client.post(url + "run/", {"run": RUN})]
    respuestas.append(client.post(url + "ubicacion/", {"latitud": lat, "longitud": LON, "precision": 5}))
    with mock.patch.object(servicio, "comparar", return_value=resultado(coincide)):
        for _ in range(2 if not coincide else 1):
            respuestas.append(subir_selfie(client, url))
            respuestas.append(client.get(url + "estado/"))
    final = client.get(url)
    respuestas.append(final)
    assert "Proceso completado" in final.content.decode()
    for r in respuestas:
        texto = r.content.decode().lower()
        for prohibido in ("distancia", "dentro_geocerca", "biometria_ok", "puntaje", "coincide",
                          "alerta", "revision", "umbral", "0.7"):
            assert prohibido not in texto, prohibido


# --- S2-06: reutilización, expiración y bloqueo ----------------------------------------

def _completar(client, url):
    pasar_run_y_gps(client, url)
    with mock.patch.object(servicio, "comparar", return_value=resultado(True)):
        subir_selfie(client, url)


def test_recargar_al_terminar_no_es_reutilizacion(client, enlace, instancia, sin_cola):
    _, url = enlace
    _completar(client, url)
    assert client.get(url).status_code == 200
    assert not EventoSeguridad.objects.filter(tipo="REUSO_TOKEN").exists()
    # Sprint 3: el motor la clasifica como verificada, sin alerta de seguridad
    assert Clasificacion.objects.get(instancia=instancia).resultado == "VERIFICADO"


def test_reutilizar_desde_otro_dispositivo_genera_alerta(client, enlace, instancia, sin_cola):
    _, url = enlace
    _completar(client, url)
    assert Client().get(url).status_code == 410
    assert EventoSeguridad.objects.filter(tipo="REUSO_TOKEN").exists()
    c = Clasificacion.objects.get(instancia=instancia)
    assert (c.resultado, c.regla_codigo, c.prioridad) == ("ALERTA_SEGURIDAD", "R-SEG-01", "ALTA")


def test_seguridad_prevalece_sobre_baja_precision_y_no_al_reves(instancia):
    token, _ = tokens.reemplazar(instancia)
    servicios.registrar_alerta(instancia, "ALERTA_BAJA_CONFIANZA", "R-PRE-01", "MEDIA")
    servicios.alerta_seguridad(token)
    servicios.registrar_alerta(instancia, "ALERTA_BAJA_CONFIANZA", "R-PRE-01", "MEDIA")
    servicios.alerta_tiempo(instancia)
    assert Clasificacion.objects.get(instancia=instancia).resultado == "ALERTA_SEGURIDAD"


def test_token_expirado_sin_uso_se_reenvia_dentro_de_la_tolerancia(client, enlace, instancia):
    token, url = enlace
    Token.objects.filter(pk=token.pk).update(expira_en=timezone.now() - timedelta(seconds=1))
    InstanciaControl.objects.filter(pk=instancia.pk).update(
        ventana_inicio=timezone.now() - timedelta(hours=2, seconds=1),
        ventana_fin=timezone.now() + timedelta(minutes=30))
    assert client.get(url).status_code == 410
    with mock.patch.object(tareas, "encolar_notificacion",
                           side_effect=lambda i: tareas.notificar(i.pk)):
        assert tareas.reenviar_pendientes() == 1
    instancia.refresh_from_db()
    nuevo = instancia.tokens.get(estado="ACTIVO")
    assert nuevo.reemplaza_a == token and nuevo.expira_en == instancia.ventana_fin
    assert len(mail.outbox) == 1
    token.refresh_from_db()
    assert token.estado == "EXPIRADO"


def test_token_bloqueado_no_se_reenvia(enlace):
    token, _ = enlace
    Token.objects.filter(pk=token.pk).update(bloqueado_hasta=timezone.now() + timedelta(minutes=15))
    EnvioNotificacion.objects.create(instancia=token.instancia, token=token, canal="CORREO",
                                     destino_enmascarado="x", estado="ENVIADO")
    with mock.patch.object(tareas, "encolar_notificacion") as cola:
        tareas.reenviar_pendientes()
    cola.assert_not_called()


# --- S2-09: ventana de tolerancia ------------------------------------------------------

def test_vencida_sin_verificar_genera_alerta_de_tiempo(enlace, instancia):
    token, _ = enlace
    InstanciaControl.objects.filter(pk=instancia.pk).update(
        ventana_fin=timezone.now() - timedelta(seconds=1))
    assert tareas.cerrar_vencidas() == 1
    instancia.refresh_from_db()
    token.refresh_from_db()
    assert instancia.estado == "EXPIRADA" and token.estado == "EXPIRADO"
    c = instancia.clasificacion
    assert (c.resultado, c.regla_codigo, c.prioridad) == ("ALERTA_TIEMPO", "R-TMP-01", "ALTA")
    with mock.patch.object(tareas, "encolar_notificacion") as cola:
        tareas.reenviar_pendientes()
    cola.assert_not_called()


def test_vigente_y_completada_no_generan_alerta(client, enlace, instancia, sin_cola):
    _, url = enlace
    assert tareas.cerrar_vencidas() == 0
    _completar(client, url)
    InstanciaControl.objects.filter(pk=instancia.pk).update(
        ventana_fin=timezone.now() - timedelta(seconds=1))
    assert tareas.cerrar_vencidas() == 0
    # Sprint 3: la completada queda verificada y el cierre de ventanas no la toca
    assert Clasificacion.objects.get(instancia=instancia).resultado == "VERIFICADO"


def test_espera_la_comparacion_en_curso_antes_de_cerrar(enlace, instancia):
    token, _ = enlace
    IntentoVerificacion.objects.create(token=token, run_ok=True, procesando=True)
    InstanciaControl.objects.filter(pk=instancia.pk).update(
        ventana_fin=timezone.now() - timedelta(minutes=1))
    assert tareas.cerrar_vencidas() == 0
    InstanciaControl.objects.filter(pk=instancia.pk).update(
        ventana_fin=timezone.now() - timedelta(minutes=11))
    assert tareas.cerrar_vencidas() == 1
    assert not token.intentos.get().procesando


def test_enrolamiento_no_recibe_alerta_de_tiempo(persona):
    token, _ = tokens.emitir(persona, "ENROLAMIENTO", 24)
    InstanciaControl.objects.filter(pk=token.instancia_id).update(
        ventana_fin=timezone.now() - timedelta(hours=1))
    assert tareas.cerrar_vencidas() == 0


def test_baja_no_notifica_ni_recibe_alerta(instancia):
    PersonaControlada.objects.filter(pk=instancia.persona_id).update(estado="BAJA")
    tareas.notificar(instancia.pk)
    assert not instancia.tokens.exists() and not mail.outbox
    InstanciaControl.objects.filter(pk=instancia.pk).update(
        ventana_fin=timezone.now() - timedelta(seconds=1))
    assert tareas.cerrar_vencidas() == 1
    assert not Clasificacion.objects.exists()


# --- S2-08: lanzar ---------------------------------------------------------------------

@pytest.fixture
def varias(datos_persona, admin_casos):
    return [crear_persona(datos_persona, admin_casos, run=run) for run in
            ("11.111.111-1", "22.222.222-2", "33.333.333-3", "44.444.444-4", "55.555.555-5")]


def lanzar(client, usuario, **datos):
    client.force_login(usuario)
    with mock.patch.object(tareas, "encolar_notificacion") as cola:
        r = client.post(reverse("verificacion:lanzar"), datos)
    return r, cola


def test_muestra_aleatoria_registrada_y_reproducible(client, carabinero, varias):
    r, cola = lanzar(client, carabinero, alcance="muestra", tamano=2, comuna="")
    assert r.status_code == 302 and cola.call_count == 2
    muestra = MuestraAleatoria.objects.get()
    assert muestra.tamano == 2 and muestra.funcionario == carabinero
    elegidas = {i.persona_id for i in muestra.instancias.all()}
    assert all(i.tipo == "ALEATORIA" for i in muestra.instancias.all())
    candidatas = list(PersonaControlada.objects.filter(pk__in=muestra.criterio["candidatas"]))
    assert {p.pk for p in servicios.seleccionar_muestra(candidatas, 2, muestra.semilla)} == elegidas


def test_muestra_mayor_que_las_candidatas_se_ajusta(client, carabinero, varias):
    lanzar(client, carabinero, alcance="muestra", tamano=50, comuna="")
    assert MuestraAleatoria.objects.get().tamano == 5


def test_lanzar_a_todas_omite_a_quien_tiene_un_control_abierto(client, admin_casos, varias):
    servicios.crear_instancia(varias[0], "DIARIA")
    r, cola = lanzar(client, admin_casos, alcance="todas", comuna="")
    assert cola.call_count == 4
    assert InstanciaControl.objects.filter(tipo="MANUAL").count() == 4


def test_lanzar_a_una_persona_por_run(client, carabinero, varias):
    r, cola = lanzar(client, carabinero, alcance="una", run="22222222-2", comuna="")
    assert r.status_code == 302
    assert cola.call_args.args[0].persona == varias[1]


@pytest.mark.parametrize("run", ["22.222.222-3", "66.666.666-6"])
def test_run_invalido_o_inexistente(client, carabinero, varias, run):
    r, cola = lanzar(client, carabinero, alcance="una", run=run, comuna="")
    assert r.status_code == 200 and not cola.called


def test_filtro_por_comuna(client, carabinero, varias):
    Domicilio.objects.filter(persona=varias[0]).update(comuna="MAIPU")
    r, cola = lanzar(client, carabinero, alcance="todas", comuna="MAIPU")
    assert cola.call_count == 1 and cola.call_args.args[0].persona == varias[0]


def test_lanzar_queda_auditado(client, carabinero, varias):
    from apps.core.models import Auditoria
    lanzar(client, carabinero, alcance="una", run=varias[0].run, comuna="")
    assert Auditoria.objects.filter(accion="lanzar_verificacion", usuario=carabinero).count() == 1


def test_pantallas_internas_exigen_rol(client, django_user_model, carabinero, admin_casos):
    for nombre in ("lanzar", "envios"):
        url = reverse(f"verificacion:{nombre}")
        assert client.get(url).status_code == 302  # sin sesión: al login
        client.force_login(django_user_model.objects.create_user(username="sinrol", password="x") if
                           not django_user_model.objects.filter(username="sinrol").exists() else
                           django_user_model.objects.get(username="sinrol"))
        assert client.get(url).status_code == 403
        for usuario in (carabinero, admin_casos):
            client.force_login(usuario)
            assert client.get(url).status_code == 200
        client.logout()


def test_formulario_sin_personas_avisa(client, carabinero):
    client.force_login(carabinero)
    r = client.post(reverse("verificacion:lanzar"), {"alcance": "todas", "comuna": ""})
    assert r.status_code == 200
    assert "No hay personas disponibles" in r.content.decode()


def test_revisar_ejecuta_todo_sin_errores(enlace):
    with mock.patch.object(tareas, "encolar_notificacion"):
        tareas.revisar()
