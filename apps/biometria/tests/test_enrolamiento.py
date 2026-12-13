import io
from unittest import mock

import pytest
from django.urls import reverse
from PIL import Image

from apps.biometria import enrolamiento as reglas
from apps.biometria import servicio
from apps.biometria.models import Comparacion, Enrolamiento, ImagenCifrada
from apps.core import cifrado
from apps.core.models import AccesoImagen, Consentimiento
from apps.personas.models import PersonaControlada
from apps.verificacion import tokens
from apps.verificacion.models import EventoSeguridad


def jpeg(color=(200, 150, 120), tamano=(400, 500), formato="JPEG"):
    salida = io.BytesIO()
    Image.new("RGB", tamano, color).save(salida, formato)
    return salida.getvalue()


def resultado(coincide, real=True, error=""):
    return servicio.Resultado(coincide=coincide, distancia=0.2 if coincide else 0.7, umbral=0.4,
                              antispoofing_real=real, antispoofing_puntaje=0.9,
                              duracion_ms=600, version_deepface="0.0.103", error=error,
                              detector_cedula="mtcnn")


@pytest.fixture(autouse=True)
def almacen(settings, tmp_path):
    settings.BIOMETRIA_ROOT = tmp_path


@pytest.fixture
def persona(datos_persona):
    return PersonaControlada.objects.create(**datos_persona)


@pytest.fixture
def enlace(persona):
    """Devuelve la URL base del enlace de enrolamiento."""
    _, valor = tokens.emitir(persona, "ENROLAMIENTO", 24)
    return reverse("biometria:enrolamiento", args=[valor])


@pytest.fixture
def sin_cola():
    """En lugar de encolar en django-q2, la comparación se ejecuta en el momento."""
    with mock.patch.object(reglas, "encolar", side_effect=lambda e: reglas.procesar(e.pk)):
        yield


def flujo_hasta_fotos(client, enlace):
    assert client.post(enlace + "consentimiento/", {"acepto": "1"}).status_code == 200
    assert client.post(enlace + "run/", {"run": "11.111.111-1"}).status_code == 200


def subir(client, enlace):
    return client.post(enlace + "fotos/", {"cedula": io.BytesIO(jpeg(tamano=(2000, 1260))),
                                           "selfie": io.BytesIO(jpeg((90, 90, 90)))})


# --- servicio --------------------------------------------------------------------------

def test_preparar_reduce_y_quita_exif():
    grande = jpeg(tamano=(3000, 2000))
    preparada = Image.open(io.BytesIO(servicio.preparar(grande)))
    assert max(preparada.size) == 1024
    assert preparada.format == "JPEG"
    assert not preparada.getexif()


@pytest.mark.parametrize("datos,mensaje", [
    (b"no es una imagen", "no es una imagen"),
    (jpeg(tamano=(100, 100)), "poca resolución"),
    (jpeg(formato="GIF"), "Formato"),
], ids=["texto", "pequena", "gif"])
def test_preparar_rechaza(datos, mensaje):
    with pytest.raises(servicio.ImagenInvalida, match=mensaje):
        servicio.preparar(datos)


def test_comparar_usa_mtcnn_si_yunet_no_ve_el_rostro_de_la_cedula():
    """Caso real del Sprint 1: yunet no encontraba el rostro pequeño de la cédula."""
    from deepface import DeepFace

    cedula, selfie = jpeg(tamano=(800, 500)), jpeg(tamano=(400, 600))
    vector = [1.0] + [0.0] * 511

    def represent(img, model_name, detector_backend):
        es_cedula = img.shape[1] == 800
        if es_cedula and detector_backend == "yunet":
            raise ValueError("Face could not be detected")
        return [{"embedding": vector, "facial_area": {"w": 50, "h": 60}}]

    cara = [{"is_real": True, "antispoof_score": 0.99, "facial_area": {"w": 200, "h": 240}}]
    with mock.patch.object(DeepFace, "extract_faces", return_value=cara), \
            mock.patch.object(DeepFace, "represent", side_effect=represent) as rep:
        r = servicio.comparar(cedula, selfie)
    assert r.coincide and r.distancia == pytest.approx(0.0)
    assert r.detector_cedula == "mtcnn"
    assert [c.kwargs["detector_backend"] for c in rep.call_args_list] == ["yunet", "mtcnn"]


# --- flujo público ---------------------------------------------------------------------

def test_flujo_completo_aprobado(client, persona, enlace, sin_cola):
    assert client.get(enlace).status_code == 200
    flujo_hasta_fotos(client, enlace)
    with mock.patch.object(servicio, "comparar", return_value=resultado(True)):
        assert subir(client, enlace).json() == {"estado": "PROCESANDO"}
    assert client.get(enlace + "estado/").json() == {"estado": "LISTO"}

    e = Enrolamiento.objects.get()
    persona.refresh_from_db()
    assert (e.estado, e.vigente, persona.estado) == ("APROBADO", True, "ACTIVA")
    assert e.duracion_segundos is not None
    assert Consentimiento.objects.get().version_texto == "1.1"
    c = Comparacion.objects.get()
    assert (c.coincide, c.distancia, c.modelo, c.detector) == (True, 0.2, "Facenet512", "mtcnn/yunet")
    # las imágenes quedan cifradas en disco y no en la BD
    assert sorted(ImagenCifrada.objects.values_list("tipo", flat=True)) == [
        "CEDULA", "SELFIE_ENROLAMIENTO"]
    assert all(i.ruta_archivo.endswith(".enc") for i in ImagenCifrada.objects.all())
    # el enlace quedó usado; recargar la página en la misma sesión no es una alerta
    assert "Proceso completado" in client.get(enlace).content.decode()
    assert not EventoSeguridad.objects.filter(tipo="REUSO_TOKEN").exists()


def test_cedula_se_guarda_con_mas_resolucion_que_la_selfie(client, persona, enlace, sin_cola):
    flujo_hasta_fotos(client, enlace)
    with mock.patch.object(servicio, "comparar", return_value=resultado(True)):
        subir(client, enlace)
    from apps.core import cifrado
    imagen = ImagenCifrada.objects.get(tipo="CEDULA")
    tamano = Image.open(io.BytesIO(cifrado.leer_cifrado(imagen.ruta_archivo))).size
    assert max(tamano) == 1600


def test_un_reintento_y_luego_revision_manual(client, persona, enlace, sin_cola):
    flujo_hasta_fotos(client, enlace)
    with mock.patch.object(servicio, "comparar", return_value=resultado(False)):
        subir(client, enlace)
        assert client.get(enlace + "estado/").json() == {"estado": "REINTENTAR"}
        subir(client, enlace)
    assert client.get(enlace + "estado/").json() == {"estado": "LISTO"}  # la persona no ve el motivo
    e = Enrolamiento.objects.get()
    persona.refresh_from_db()
    assert (e.estado, e.intentos, persona.estado) == ("REVISION_MANUAL", 2, "REVISION_MANUAL")
    assert Comparacion.objects.count() == 2


def test_selfie_sospechosa_no_aprueba(client, persona, enlace, sin_cola):
    flujo_hasta_fotos(client, enlace)
    with mock.patch.object(servicio, "comparar",
                           return_value=resultado(False, real=False, error="anti-suplantación")):
        subir(client, enlace)
    assert Enrolamiento.objects.get().estado == "EN_CURSO"


def test_la_respuesta_nunca_incluye_el_puntaje(client, persona, enlace, sin_cola):
    flujo_hasta_fotos(client, enlace)
    with mock.patch.object(servicio, "comparar", return_value=resultado(True)):
        cuerpo = subir(client, enlace).content.decode() + client.get(enlace + "estado/").content.decode()
    assert "distancia" not in cuerpo and "0.2" not in cuerpo


def test_no_se_puede_saltar_el_run(client, persona, enlace):
    client.post(enlace + "consentimiento/", {"acepto": "1"})
    assert subir(client, enlace).status_code == 403


def test_sin_consentimiento_no_avanza(client, persona, enlace):
    assert client.post(enlace + "consentimiento/", {}).status_code == 400
    assert client.post(enlace + "run/", {"run": "11.111.111-1"}).status_code == 400


def test_run_bloqueado(client, persona, enlace):
    client.post(enlace + "consentimiento/", {"acepto": "1"})
    assert "Le quedan 2 intentos" in client.post(enlace + "run/", {"run": "12.345.678-5"}).json()["error"]
    assert "Le queda 1 intento." in client.post(enlace + "run/", {"run": "12.345.678-5"}).json()["error"]
    assert client.post(enlace + "run/", {"run": "12.345.678-5"}).status_code == 403
    assert client.get(enlace).status_code == 410


def test_run_mal_escrito_no_gasta_intentos(client, persona, enlace):
    """QA-04: un error de tipeo (dígito verificador incorrecto) no debe bloquear el enlace."""
    client.post(enlace + "consentimiento/", {"acepto": "1"})
    for _ in range(5):
        r = client.post(enlace + "run/", {"run": "12.345.678-1"})
        assert r.status_code == 400 and "dígito verificador" in r.json()["error"]
    assert client.post(enlace + "run/", {"run": "11.111.111-1"}).status_code == 200


def test_enlace_reutilizado_desde_otro_dispositivo(client, persona, enlace, sin_cola):
    flujo_hasta_fotos(client, enlace)
    with mock.patch.object(servicio, "comparar", return_value=resultado(True)):
        subir(client, enlace)
    client.cookies.clear()  # otro navegador
    assert client.get(enlace).status_code == 410
    assert EventoSeguridad.objects.filter(tipo="REUSO_TOKEN").exists()


def test_imagen_invalida(client, persona, enlace):
    flujo_hasta_fotos(client, enlace)
    r = client.post(enlace + "fotos/", {"cedula": io.BytesIO(b"x"), "selfie": io.BytesIO(jpeg())})
    assert r.status_code == 400
    assert not ImagenCifrada.objects.exists()


# --- vistas internas -------------------------------------------------------------------

def test_generar_enlace_muestra_qr_y_anula_el_anterior(client, admin_casos, persona):
    client.force_login(admin_casos)
    url = reverse("biometria:generar_enlace", args=[persona.pk])
    primera = client.post(url).content.decode()
    segunda = client.post(url).content.decode()
    assert "<svg" in segunda and 'id="enlace"' not in segunda  # solo QR y envío, sin el enlace visible
    assert persona.instancias.filter(tokens__estado="ACTIVO").count() == 1
    assert primera != segunda


def test_enviar_enlace_por_whatsapp_o_sms_queda_en_bitacora(client, admin_casos, persona):
    from apps.notificaciones import canales
    from apps.notificaciones.models import EnvioNotificacion
    client.force_login(admin_casos)
    _, valor = tokens.emitir(persona, "ENROLAMIENTO", 24)
    proveedor = mock.Mock()
    proveedor.enviar.return_value = canales.ResultadoEnvio(True, "ENVIADO", id_externo="x1")
    url = reverse("biometria:enviar_enlace", args=[persona.pk])
    with mock.patch.object(canales, "obtener", return_value=proveedor) as obtener:
        resp = client.post(url, {"token": valor, "canal": "SMS"})
    assert resp.status_code == 200 and resp.json()["ok"]
    obtener.assert_called_once_with("SMS")
    destino, mensaje = proveedor.enviar.call_args.args
    assert destino == persona.telefono and f"/enrolamiento/{valor}/" in mensaje
    envio = EnvioNotificacion.objects.get()
    assert (envio.canal, envio.estado) == ("SMS", "ENVIADO") and persona.telefono not in envio.destino_enmascarado


def test_enviar_enlace_rechaza_token_ajeno_o_anulado(client, admin_casos, persona, datos_persona):
    client.force_login(admin_casos)
    url = reverse("biometria:enviar_enlace", args=[persona.pk])
    otra = PersonaControlada.objects.create(**{**datos_persona, "run": "11111112-K"})
    _, ajeno = tokens.emitir(otra, "ENROLAMIENTO", 24)
    assert client.post(url, {"token": ajeno, "canal": "WHATSAPP"}).status_code == 400
    _, viejo = tokens.emitir(persona, "ENROLAMIENTO", 24)
    tokens.anular_activos(persona, "ENROLAMIENTO")
    assert client.post(url, {"token": viejo, "canal": "WHATSAPP"}).status_code == 400
    assert client.post(url, {"token": viejo, "canal": "CORREO"}).status_code == 400


def test_carabineros_no_genera_enlaces(client, carabinero, persona):
    client.force_login(carabinero)
    assert client.post(reverse("biometria:generar_enlace", args=[persona.pk])).status_code == 403


def test_usuario_sin_rol_no_ve_imagenes(client, grupos):
    from apps.core.models import Usuario
    usuario = Usuario.objects.create_user(username="sinrol", email="sinrol@svr.test",
                                          password="Clave-Segura-2026")
    client.force_login(usuario)
    assert client.get(reverse("biometria:imagen", args=[1])).status_code == 403


def test_ver_imagen_queda_auditado(client, admin_casos, persona, enlace, sin_cola):
    flujo_hasta_fotos(client, enlace)
    with mock.patch.object(servicio, "comparar", return_value=resultado(True)):
        subir(client, enlace)
    imagen = ImagenCifrada.objects.get(tipo="CEDULA")
    client.force_login(admin_casos)
    r = client.get(reverse("biometria:imagen", args=[imagen.pk]))
    assert r["Content-Type"] == "image/jpeg"
    assert r.content.startswith(b"\xff\xd8")
    assert "no-store" in r["Cache-Control"]
    acceso = AccesoImagen.objects.get()
    assert (acceso.usuario, acceso.imagen) == (admin_casos, imagen)


@pytest.mark.parametrize("dano", ["falta", "alterada"])
def test_imagen_no_disponible_responde_404_sin_registrar_acceso(client, admin_casos, settings,
                                                              dano):
    archivo = cifrado.guardar_cifrado(b"\xff\xd8 imagen ficticia", "enrolamiento/x")
    imagen = ImagenCifrada.objects.create(tipo="CEDULA", ruta_archivo=archivo.ruta_relativa,
                                          sha256=archivo.sha256, tamano_bytes=1)
    ruta = cifrado._ruta_absoluta(archivo.ruta_relativa)
    if dano == "falta":
        ruta.unlink()
    else:
        ruta.write_bytes(cifrado.cifrar(b"otra imagen"))  # el hash ya no coincide
    client.force_login(admin_casos)
    assert client.get(reverse("biometria:imagen", args=[imagen.pk])).status_code == 404
    assert not AccesoImagen.objects.exists()


def test_revision_manual(client, admin_casos, persona, enlace, sin_cola):
    flujo_hasta_fotos(client, enlace)
    with mock.patch.object(servicio, "comparar", return_value=resultado(False)):
        subir(client, enlace)
        subir(client, enlace)
    e = Enrolamiento.objects.get()
    client.force_login(admin_casos)
    url = reverse("biometria:revision", args=[e.pk])
    client.post(url, {"decision": "aprobar", "motivo": ""})  # sin motivo no se acepta
    e.refresh_from_db()
    assert e.estado == "REVISION_MANUAL"
    client.post(url, {"decision": "aprobar", "motivo": "Foto de cédula antigua; coincide a la vista"})
    e.refresh_from_db()
    persona.refresh_from_db()
    assert (e.estado, e.revisado_por, persona.estado) == ("APROBADO", admin_casos, "ACTIVA")


def test_consentimiento_precalienta_el_modelo_facial(client, persona, enlace, settings):
    """Al aceptar se encola una carga anticipada por proceso de la cola, para no esperar después."""
    with mock.patch("django_q.tasks.async_task") as cola:
        assert client.post(enlace + "consentimiento/", {"acepto": "1"}).status_code == 200
    tareas = [c.args[0] for c in cola.call_args_list]
    assert tareas.count("apps.biometria.servicio.precalentar") == settings.Q_CLUSTER["workers"]


# --- estado de la instancia de enrolamiento (observación de la Sprint Review, 29-11) ----

def _instancia(persona):
    return persona.instancias.get(tipo="ENROLAMIENTO")


def test_instancia_de_enrolamiento_en_curso_y_completada(client, persona, enlace, sin_cola):
    assert _instancia(persona).estado == "PENDIENTE"
    flujo_hasta_fotos(client, enlace)
    assert _instancia(persona).estado == "EN_CURSO"
    with mock.patch.object(servicio, "comparar", return_value=resultado(True)):
        subir(client, enlace)
    assert _instancia(persona).estado == "COMPLETADA"


def test_instancia_completada_tambien_si_pasa_a_revision_manual(client, persona, enlace, sin_cola):
    flujo_hasta_fotos(client, enlace)
    with mock.patch.object(servicio, "comparar", return_value=resultado(False)):
        subir(client, enlace)
        assert _instancia(persona).estado == "EN_CURSO"  # todavía tiene un reintento
        subir(client, enlace)
    assert _instancia(persona).estado == "COMPLETADA"


def test_enlace_nuevo_expira_la_instancia_anterior(client, admin_casos, persona):
    client.force_login(admin_casos)
    url = reverse("biometria:generar_enlace", args=[persona.pk])
    client.post(url)
    client.post(url)
    estados = list(persona.instancias.order_by("pk").values_list("estado", flat=True))
    assert estados == ["EXPIRADA", "PENDIENTE"]


def test_enlace_de_enrolamiento_vencido_expira_sin_clasificar(persona):
    from datetime import timedelta

    from django.utils import timezone

    from apps.priorizacion.models import Clasificacion
    from apps.verificacion import tareas
    from apps.verificacion.models import InstanciaControl

    token, _ = tokens.emitir(persona, "ENROLAMIENTO", 24)
    InstanciaControl.objects.filter(pk=token.instancia_id).update(
        ventana_fin=timezone.now() - timedelta(seconds=1))
    assert tareas.cerrar_enrolamientos_vencidos() == 1
    token.refresh_from_db()
    assert (_instancia(persona).estado, token.estado) == ("EXPIRADA", "EXPIRADO")
    assert not Clasificacion.objects.exists()
    assert tareas.cerrar_enrolamientos_vencidos() == 0


def test_consentimiento_indica_como_ejercer_los_derechos(client, persona, enlace):
    """QA-06 (D1): el texto dice a quién y por qué medio pedir acceso, supresión o retiro."""
    texto = reglas.texto_consentimiento()
    assert "versión 1.1" in texto
    assert 'href="mailto:gabriela.tesis.unab@gmail.com"' in texto
    assert "gabriela.tesis.unab@gmail.com" in client.get(enlace).content.decode()
    client.post(enlace + "consentimiento/", {"acepto": "1"})
    import hashlib
    c = Consentimiento.objects.get()
    assert c.hash_texto == hashlib.sha256(texto.encode()).hexdigest()


def test_la_pagina_de_enrolamiento_enlaza_el_instructivo(client, enlace):
    respuesta = client.get(enlace)
    assert respuesta.status_code == 200
    assert reverse("core:instructivo_pdf") in respuesta.content.decode()
