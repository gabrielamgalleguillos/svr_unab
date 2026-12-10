"""Sprint 3: motor de reglas, listado priorizado, mapa, visitas, revisión manual,
indicadores y exportación. Con datos ficticios, sin imágenes reales ni DeepFace."""
import csv
import io
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.biometria.models import Comparacion, ImagenCifrada
from apps.core import cifrado, roles
from apps.core.models import AccesoImagen, Auditoria, Usuario
from apps.personas.models import Domicilio, PersonaControlada
from apps.priorizacion import reglas, servicios as prio
from apps.priorizacion.models import Clasificacion, VisitaPresencial
from apps.verificacion import servicios, tareas, tokens
from apps.verificacion.models import EventoSeguridad, InstanciaControl, IntentoVerificacion

LAT, LON = -33.45, -70.66
RUNS = ["11.111.111-1", "22.222.222-2", "33.333.333-3", "44.444.444-4", "55.555.555-5"]


@pytest.fixture(autouse=True)
def almacen(settings, tmp_path):
    settings.BIOMETRIA_ROOT = tmp_path


def crear_persona(datos_persona, admin_casos, n=0, comuna="SANTIAGO", nombres="Persona"):
    hoy = timezone.localdate()
    persona = PersonaControlada.objects.create(**{
        **datos_persona, "run": RUNS[n], "nombres": nombres, "apellidos": f"Ficticia {n}",
        "estado": PersonaControlada.Estado.ACTIVA, "email": f"p{n}@svr.test",
        "fecha_inicio_pena": hoy - timedelta(days=30), "fecha_fin_pena": hoy + timedelta(days=30)})
    Domicilio.objects.create(persona=persona, direccion_texto=f"CALLE FICTICIA {n}",
                             comuna=comuna, latitud=LAT, longitud=LON, radio_metros=100,
                             fuente_geocodificacion="MANUAL", precision_geocodificacion="ALTA",
                             creado_por=admin_casos)
    return persona


@pytest.fixture
def persona(datos_persona, admin_casos):
    return crear_persona(datos_persona, admin_casos)


def caso(persona, *, dentro=True, bio=True, precision=10.0, distancia=None, abierta=False,
         inicio=None):
    """Instancia con un intento terminado (o abierta), sin pasar por la interfaz."""
    instancia = servicios.crear_instancia(persona, InstanciaControl.Tipo.MANUAL)
    if inicio is not None:
        InstanciaControl.objects.filter(pk=instancia.pk).update(
            ventana_inicio=inicio, ventana_fin=inicio + timedelta(hours=2, minutes=30))
        instancia.refresh_from_db()
    token, _ = tokens.reemplazar(instancia)
    if abierta:
        return instancia
    intento = IntentoVerificacion.objects.create(
        token=token, run_ok=True, latitud=LAT, longitud=LON, precision_metros=precision,
        distancia_metros=distancia if distancia is not None else (20 if dentro else 900),
        dentro_geocerca=dentro, biometria_ok=bio, intentos_faciales=1 if bio else 2,
        revision_manual=not bio, finalizado_en=timezone.now())
    ImagenCifrada.objects.create(tipo=ImagenCifrada.Tipo.SELFIE_VERIFICACION, ruta_archivo="x",
                                 sha256="0" * 64, tamano_bytes=1, intento=intento)
    tokens.marcar_usado(token)
    instancia.estado = InstanciaControl.Estado.COMPLETADA
    instancia.save(update_fields=["estado"])
    reglas.clasificar(instancia)
    return instancia


def usuario_carabinero(grupos, nombre):
    u = Usuario.objects.create_user(username=nombre, email=f"{nombre}@svr.test",
                                    password="Clave-Segura-2026", nombre_completo=nombre,
                                    institucion=Usuario.Institucion.CARABINEROS)
    u.groups.add(grupos[roles.CARABINEROS])
    return u


# --- S3-01: motor de reglas ------------------------------------------------------------

@pytest.mark.parametrize("dentro,bio,precision,esperado", [
    (True, True, 10, ("VERIFICADO", "BAJA", "R-OK-01")),
    (False, True, 10, ("ALERTA_GPS", "ALTA", "R-GEO-01")),
    (False, False, 10, ("ALERTA_GPS_BIOMETRIA", "ALTA", "R-MIX-01")),
    (True, False, 10, ("ALERTA_BIOMETRIA", "MEDIA", "R-BIO-01")),
    (True, True, 250, ("ALERTA_BAJA_CONFIANZA", "MEDIA", "R-PRE-01")),
    (False, True, 250, ("ALERTA_GPS", "ALTA", "R-GEO-01")),  # GEO-01 va antes que PRE-01
    (True, False, 250, ("ALERTA_BIOMETRIA", "MEDIA", "R-BIO-01")),
])
def test_reglas_en_orden(persona, dentro, bio, precision, esperado):
    c = caso(persona, dentro=dentro, bio=bio, precision=precision).clasificacion
    assert (c.resultado, c.prioridad, c.regla_codigo) == esperado
    assert c.regla_version == reglas.VERSION


def test_guarda_las_entradas_evaluadas(persona):
    c = caso(persona, dentro=False, distancia=432.17).clasificacion
    assert c.detalle["distancia_metros"] == 432.2 and c.detalle["dentro_geocerca"] is False
    assert c.detalle["biometria_ok"] is True and "selfie_entregada" in c.detalle
    assert IntentoVerificacion.objects.filter(pk=c.detalle["intento"]).exists()


def test_instancia_abierta_no_se_clasifica(persona):
    instancia = caso(persona, abierta=True)
    assert reglas.evaluar(instancia) is None
    assert reglas.clasificar(instancia) is None
    assert not Clasificacion.objects.exists()


def test_vencida_es_alerta_de_tiempo(persona):
    instancia = caso(persona, abierta=True)
    InstanciaControl.objects.filter(pk=instancia.pk).update(
        ventana_fin=timezone.now() - timedelta(seconds=1))
    tareas.cerrar_vencidas()
    c = Clasificacion.objects.get(instancia=instancia)
    assert (c.resultado, c.regla_codigo) == ("ALERTA_TIEMPO", "R-TMP-01")


def test_selfie_entregada_despues_de_la_ventana_es_alerta_de_tiempo(persona):
    instancia = caso(persona)
    ImagenCifrada.objects.filter(intento__token__instancia=instancia).update(
        creado_en=instancia.ventana_fin + timedelta(seconds=1))
    c = reglas.clasificar(instancia)
    assert (c.resultado, c.regla_codigo) == ("ALERTA_TIEMPO", "R-TMP-01")


def test_reutilizar_un_enlace_verificado_genera_alerta_de_seguridad(persona):
    instancia = caso(persona)
    assert instancia.clasificacion.resultado == "VERIFICADO"
    token = instancia.tokens.get()
    EventoSeguridad.objects.create(token=token, tipo=EventoSeguridad.Tipo.REUSO_TOKEN)
    servicios.alerta_seguridad(token)
    c = Clasificacion.objects.get(instancia=instancia)
    assert (c.resultado, c.regla_codigo, c.prioridad) == ("ALERTA_SEGURIDAD", "R-SEG-01", "ALTA")
    assert c.detalle == {"reutilizaciones": 1}


def test_la_alerta_provisoria_se_reemplaza_al_cerrar(persona):
    instancia = caso(persona, abierta=True)
    servicios.registrar_alerta(instancia, "ALERTA_BAJA_CONFIANZA", "R-PRE-01", "MEDIA")
    token = instancia.tokens.get()
    IntentoVerificacion.objects.create(token=token, run_ok=True, dentro_geocerca=False,
                                       distancia_metros=900, precision_metros=250,
                                       biometria_ok=True, finalizado_en=timezone.now())
    InstanciaControl.objects.filter(pk=instancia.pk).update(estado="COMPLETADA")
    instancia.refresh_from_db()
    reglas.clasificar(instancia)
    assert Clasificacion.objects.get(instancia=instancia).regla_codigo == "R-GEO-01"
    assert Clasificacion.objects.count() == 1


def test_el_motor_no_pisa_una_revision_salvo_por_seguridad(persona, carabinero):
    instancia = caso(persona, bio=False)
    reglas.reclasificar(instancia.clasificacion, True, "Foto oscura, rasgos coinciden",
                        carabinero)
    reglas.clasificar(instancia)
    assert Clasificacion.objects.get(instancia=instancia).regla_codigo == "R-MAN-01"
    EventoSeguridad.objects.create(token=instancia.tokens.get(), tipo="REUSO_TOKEN")
    reglas.clasificar(instancia)
    c = Clasificacion.objects.get(instancia=instancia)
    assert c.resultado == "ALERTA_SEGURIDAD" and c.regla_original == "R-BIO-01"


@pytest.mark.parametrize("ajuste,dentro", [(0.5, True), (-0.5, False)])
def test_borde_de_la_geocerca(persona, ajuste, dentro):
    """En el radio exacto cuenta como dentro (distancia ≤ radio)."""
    instancia = caso(persona, abierta=True)
    lat = LAT - 0.0009  # unos 100 m al sur
    distancia = servicios.distancia_metros(lat, LON, LAT, LON)
    Domicilio.objects.filter(persona=persona).update(radio_metros=round(distancia + ajuste))
    intento = IntentoVerificacion.objects.create(token=instancia.tokens.get(), run_ok=True)
    servicios.registrar_ubicacion(intento, lat, LON, 5)
    assert intento.dentro_geocerca is dentro


def test_baja_no_se_clasifica_al_vencer(persona):
    instancia = caso(persona, abierta=True)
    PersonaControlada.objects.filter(pk=persona.pk).update(estado="BAJA")
    InstanciaControl.objects.filter(pk=instancia.pk).update(
        ventana_fin=timezone.now() - timedelta(seconds=1))
    tareas.cerrar_vencidas()
    assert not Clasificacion.objects.exists()


def test_el_panel_cuenta_los_verificados_de_hoy(client, persona, carabinero):
    caso(persona)
    client.force_login(carabinero)
    assert client.get(reverse("core:inicio")).context["verificados_hoy"] == 1


# --- S3-02: listado priorizado ---------------------------------------------------------

@pytest.fixture
def varias(datos_persona, admin_casos):
    """Cuatro personas ficticias con distintos resultados hoy."""
    a = crear_persona(datos_persona, admin_casos, 0, "SANTIAGO", "Alta")
    m = crear_persona(datos_persona, admin_casos, 1, "PROVIDENCIA", "Media")
    b = crear_persona(datos_persona, admin_casos, 2, "SANTIAGO", "Baja")
    p = crear_persona(datos_persona, admin_casos, 3, "SANTIAGO", "Pendiente")
    caso(a)                       # VERIFICADO, pero tiene otra más grave
    caso(a, dentro=False)         # ALERTA_GPS (alta)
    caso(m, bio=False)            # ALERTA_BIOMETRIA (media)
    caso(b)                       # VERIFICADO (baja)
    abierta = caso(p, abierta=True)
    servicios.registrar_alerta(abierta, "ALERTA_BAJA_CONFIANZA", "R-PRE-01", "MEDIA")
    return a, m, b, p


def test_una_fila_por_persona_en_orden(varias):
    a, m, b, p = varias
    filas = prio.listado(timezone.localdate())
    assert [f.persona for f in filas] == [a, m, p, b]
    assert [f.prioridad for f in filas] == ["ALTA", "MEDIA", "PENDIENTE", "BAJA"]
    assert filas[0].clasificacion.regla_codigo == "R-GEO-01"
    assert filas[2].clasificacion is None  # la alerta provisoria no cuenta hasta cerrar
    assert prio.conteo(filas) == {"ALTA": 1, "MEDIA": 1, "BAJA": 1, "PENDIENTE": 1}


def test_filtros_por_comuna_prioridad_y_fecha(varias):
    a, m, b, p = varias
    hoy = timezone.localdate()
    assert [f.persona for f in prio.listado(hoy, comuna="PROVIDENCIA")] == [m]
    assert [f.persona for f in prio.listado(hoy, prioridad="BAJA")] == [b]
    assert prio.listado(hoy - timedelta(days=1)) == []


def test_listado_para_ambos_roles(client, varias, admin_casos, carabinero):
    url = reverse("priorizacion:listado")
    assert client.get(url).status_code == 302  # sin sesión: al login
    client.force_login(admin_casos)
    r = client.get(url)
    assert r.status_code == 200
    texto = r.content.decode()  # solo consulta: no registra visitas
    assert "Registrar visita" not in texto and "Pendiente de visita" in texto
    client.force_login(carabinero)
    r = client.get(url, {"comuna": "SANTIAGO"})
    assert r.status_code == 200
    texto = r.content.decode()
    assert "R-GEO-01" in texto and "Registrar visita" in texto
    assert "PROVIDENCIA" not in [f.domicilio.comuna for f in r.context["filas"]]


@pytest.mark.parametrize("nombre", ["listado", "exportar", "mapa", "visitas", "revisiones",
                                    "indicadores"])
def test_el_administrador_consulta_todas_las_pantallas(client, admin_casos, nombre):
    client.force_login(admin_casos)
    assert client.get(reverse(f"priorizacion:{nombre}")).status_code == 200


def test_el_administrador_no_registra_ni_edita_visitas(client, admin_casos, carabinero, persona):
    instancia = caso(persona, dentro=False)
    client.force_login(admin_casos)
    url = reverse("priorizacion:visita_nueva", args=[persona.pk])
    assert client.get(url).status_code == 403
    assert client.post(url, {"resultado": "PRESENTE"}).status_code == 403
    assert not VisitaPresencial.objects.exists()
    visita = VisitaPresencial.objects.create(
        persona=persona, clasificacion=instancia.clasificacion, funcionario=carabinero,
        fecha_visita=timezone.now(), resultado=VisitaPresencial.Resultado.PRESENTE)
    assert client.get(reverse("priorizacion:visita_editar", args=[visita.pk])).status_code == 403


# --- S3-03: mapa -----------------------------------------------------------------------

def test_mapa_con_domicilio_geocerca_y_ultima_ubicacion(client, varias, carabinero):
    client.force_login(carabinero)
    r = client.get(reverse("priorizacion:mapa"))
    assert r.status_code == 200
    puntos = {p["nombre"]: p for p in r.context["puntos"]}
    alta = puntos["ALTA FICTICIA 0"]
    assert alta["prioridad"] == "ALTA" and alta["radio"] == 100
    assert alta["ultima"]["lat"] == LAT and alta["ultima"]["distancia"] is not None
    assert puntos["PENDIENTE FICTICIA 3"]["ultima"] is None
    assert not any("run" in p for p in r.context["puntos"])  # el mapa no lleva el RUN


# --- S3-04: visitas --------------------------------------------------------------------

def test_registrar_visita(client, persona, carabinero):
    c = caso(persona, dentro=False).clasificacion
    client.force_login(carabinero)
    url = reverse("priorizacion:visita_nueva", args=[persona.pk])
    pagina = client.get(url, {"caso": c.pk})
    assert pagina.status_code == 200 and "---------" not in pagina.content.decode()
    ahora = timezone.localtime().strftime("%Y-%m-%dT%H:%M")
    r = client.post(url, {"caso": c.pk, "fecha_visita": ahora, "resultado": "AUSENTE",
                          "observaciones": "No había nadie"})
    assert r.status_code == 302
    v = VisitaPresencial.objects.get()
    assert (v.funcionario, v.clasificacion, v.resultado) == (carabinero, c, "AUSENTE")
    assert Auditoria.objects.filter(accion="registrar_visita", entidad_id=str(v.pk)).exists()
    # En el listado ya aparece como visitada
    assert prio.listado(timezone.localdate())[0].visita == v


def test_visita_no_puede_quedar_en_el_futuro(client, persona, carabinero):
    client.force_login(carabinero)
    futuro = (timezone.localtime() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    r = client.post(reverse("priorizacion:visita_nueva", args=[persona.pk]),
                    {"fecha_visita": futuro, "resultado": "PRESENTE"})
    assert r.status_code == 200 and not VisitaPresencial.objects.exists()


def test_caso_de_otra_persona_no_se_asocia(client, datos_persona, admin_casos, persona,
                                           carabinero):
    otra = crear_persona(datos_persona, admin_casos, 1)
    ajeno = caso(otra, dentro=False).clasificacion
    client.force_login(carabinero)
    client.post(reverse("priorizacion:visita_nueva", args=[persona.pk]),
                {"caso": ajeno.pk, "fecha_visita": timezone.localtime().strftime(
                    "%Y-%m-%dT%H:%M"), "resultado": "PRESENTE"})
    assert VisitaPresencial.objects.get().clasificacion is None


def test_solo_el_autor_edita_su_visita(client, persona, carabinero, grupos):
    visita = VisitaPresencial.objects.create(persona=persona, funcionario=carabinero,
                                             fecha_visita=timezone.now(), resultado="AUSENTE")
    url = reverse("priorizacion:visita_editar", args=[visita.pk])
    otro = usuario_carabinero(grupos, "otro.funcionario")
    client.force_login(otro)
    assert client.get(url).status_code == 403
    assert client.post(url, {"fecha_visita": "2026-11-01T22:00",
                             "resultado": "PRESENTE"}).status_code == 403
    client.force_login(carabinero)
    r = client.post(url, {"fecha_visita": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
                          "resultado": "PRESENTE", "observaciones": "Corregido"})
    assert r.status_code == 302
    visita.refresh_from_db()
    assert visita.resultado == "PRESENTE"
    registro = Auditoria.objects.get(accion="editar_visita")
    assert registro.detalle["antes"]["resultado"] == "AUSENTE"


# --- S3-06: revisión manual ------------------------------------------------------------

def test_confirmar_identidad_dentro_queda_verificado(client, persona, carabinero):
    c = caso(persona, bio=False).clasificacion
    client.force_login(carabinero)
    assert c in list(client.get(reverse("priorizacion:revisiones")).context["pendientes"])
    url = reverse("priorizacion:revision", args=[c.pk])
    assert client.get(url).status_code == 200
    r = client.post(url, {"decision": "confirmar", "motivo": "Foto oscura; rasgos coinciden"})
    assert r.status_code == 302
    c.refresh_from_db()
    assert (c.resultado, c.prioridad, c.regla_codigo) == ("VERIFICADO", "BAJA", "R-MAN-01")
    assert (c.resultado_original, c.regla_original) == ("ALERTA_BIOMETRIA", "R-BIO-01")
    assert c.reclasificada_por == carabinero and c.reclasificada_en is not None
    assert not IntentoVerificacion.objects.get(pk=c.detalle["intento"]).revision_manual
    assert Auditoria.objects.filter(accion="revision_verificacion").exists()
    # Ya resuelto: no se puede decidir de nuevo
    client.post(url, {"decision": "mantener", "motivo": "Cambio de opinión posterior"})
    c.refresh_from_db()
    assert c.regla_codigo == "R-MAN-01"


def test_el_administrador_de_casos_decide_la_revision(client, persona, admin_casos, carabinero):
    c = caso(persona, bio=False).clasificacion
    client.force_login(admin_casos)
    assert c in list(client.get(reverse("priorizacion:revisiones")).context["pendientes"])
    url = reverse("priorizacion:revision", args=[c.pk])
    r = client.post(url, {"decision": "mantener", "motivo": "No es la misma persona"})
    assert r.status_code == 302
    c.refresh_from_db()
    assert c.reclasificada_por == admin_casos and c.resultado == "ALERTA_BIOMETRIA"
    assert Auditoria.objects.filter(accion="revision_verificacion", usuario=admin_casos).exists()
    # Lo que decidió un rol ya no lo puede cambiar el otro
    client.force_login(carabinero)
    client.post(url, {"decision": "confirmar", "motivo": "Rasgos coinciden en ambas fotos"})
    c.refresh_from_db()
    assert c.reclasificada_por == admin_casos


def test_confirmar_identidad_fuera_queda_alerta_gps(persona, carabinero):
    c = caso(persona, dentro=False, bio=False).clasificacion
    reglas.reclasificar(c, True, "Rasgos coinciden en ambas fotos", carabinero)
    c.refresh_from_db()
    assert (c.resultado, c.prioridad, c.regla_original) == ("ALERTA_GPS", "ALTA", "R-MIX-01")


def test_mantener_la_alerta_registra_la_decision(client, persona, carabinero):
    c = caso(persona, bio=False).clasificacion
    client.force_login(carabinero)
    url = reverse("priorizacion:revision", args=[c.pk])
    assert client.post(url, {"decision": "mantener", "motivo": "corto"}).status_code == 200
    client.post(url, {"decision": "mantener", "motivo": "No es la misma persona"})
    c.refresh_from_db()
    assert (c.resultado, c.regla_codigo) == ("ALERTA_BIOMETRIA", "R-BIO-01")
    assert c.regla_original == "R-BIO-01" and c.motivo_reclasificacion
    assert c not in list(client.get(reverse("priorizacion:revisiones")).context["pendientes"])


def test_carabineros_ve_las_fotos_de_la_revision_con_auditoria(client, persona, carabinero):
    c = caso(persona, bio=False).clasificacion
    archivo = cifrado.guardar_cifrado(b"\xff\xd8 foto ficticia", "verificacion/x")
    selfie = ImagenCifrada.objects.get(intento_id=c.detalle["intento"])
    ImagenCifrada.objects.filter(pk=selfie.pk).update(ruta_archivo=archivo.ruta_relativa,
                                                      sha256=archivo.sha256)
    Comparacion.objects.create(imagen_referencia=selfie, imagen_sonda=selfie, modelo="Facenet512",
                               detector="yunet", distancia=0.47, umbral=0.4, coincide=False,
                               duracion_ms=1, version_deepface="0.0.103")
    client.force_login(carabinero)
    r = client.get(reverse("priorizacion:revision", args=[c.pk]))
    assert "0.47" in r.content.decode() or "0,47" in r.content.decode()
    imagen = client.get(reverse("biometria:imagen", args=[selfie.pk]),
                        {"motivo": "Revisión manual de la verificación"})
    assert imagen.status_code == 200
    acceso = AccesoImagen.objects.get()
    assert acceso.usuario == carabinero and acceso.motivo.startswith("Revisión manual")


# --- S3-05: indicadores ----------------------------------------------------------------

def test_reduccion_de_visitas_a_cumplidores(client, datos_persona, admin_casos, carabinero):
    personas = [crear_persona(datos_persona, admin_casos, n) for n in range(4)]
    for p in personas[:3]:
        caso(p)                          # 3 verificados
    caso(personas[3], dentro=False)      # 1 alerta
    for resultado in ("PRESENTE", "AUSENTE"):
        VisitaPresencial.objects.create(persona=personas[3], funcionario=carabinero,
                                        fecha_visita=timezone.now(), resultado=resultado)
    datos = prio.indicadores(timezone.localdate(), 7)
    assert (datos["instancias"], datos["verificados"], datos["presentes"]) == (4, 3, 1)
    assert datos["reduccion"] == 75  # 1 − 1 ÷ (3 + 1)
    assert datos["cumplimiento"] == 75
    assert datos["graficos"]["verificados"][-1] == 3 and datos["graficos"]["alertas"][-1] == 1
    assert datos["graficos"]["tipos"] == ["Fuera de la geocerca"]
    client.force_login(carabinero)
    r = client.get(reverse("priorizacion:indicadores"), {"dias": "999"})
    assert r.status_code == 200 and r.context["dias"] == 14


def test_indicadores_sin_datos(client, carabinero):
    datos = prio.indicadores(timezone.localdate(), 7)
    assert datos["reduccion"] is None and datos["cumplimiento"] is None
    client.force_login(carabinero)
    assert client.get(reverse("priorizacion:indicadores")).status_code == 200


# --- S3-07: exportación ----------------------------------------------------------------

def test_exportar_csv_queda_auditado(client, datos_persona, admin_casos, carabinero):
    peligrosa = crear_persona(datos_persona, admin_casos, 0, nombres="=HYPERLINK(1)")
    caso(peligrosa, dentro=False)
    client.force_login(carabinero)
    r = client.get(reverse("priorizacion:exportar"), {"prioridad": "ALTA"})
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    assert "attachment" in r["Content-Disposition"]
    texto = r.content.decode("utf-8")
    assert texto.startswith("﻿")
    filas = list(csv.reader(io.StringIO(texto.lstrip("﻿")), delimiter=";"))
    assert filas[0][0] == "Prioridad" and len(filas) == 2
    assert filas[1][2].startswith("'=")  # no se interpreta como fórmula en Excel
    assert filas[1][6] == "R-GEO-01"
    registro = Auditoria.objects.get(accion="exportar_listado")
    assert registro.detalle["filas"] == 1 and registro.detalle["prioridad"] == "ALTA"


def test_visita_muestra_fotos_y_ubicacion_para_identificar(client, persona, carabinero):
    """Al registrar la visita se ven las selfies y desde dónde verificó (sin auditar hasta pedirlas)."""
    c = caso(persona, dentro=False).clasificacion
    selfie = ImagenCifrada.objects.get(tipo=ImagenCifrada.Tipo.SELFIE_VERIFICACION)
    client.force_login(carabinero)
    pagina = client.get(reverse("priorizacion:visita_nueva", args=[persona.pk]),
                        {"caso": c.pk}).content.decode()
    assert f'data-src="{reverse("biometria:imagen", args=[selfie.pk])}' in pagina
    assert "Desde donde verificó" in pagina and "a 900 m del domicilio" in pagina
    assert '"verificacion": {"lat": ' in pagina
    assert not AccesoImagen.objects.exists()  # las fotos solo se cargan al tocar «Ver fotos»
    # Sin caso también muestra la última verificación de la persona
    pagina = client.get(reverse("priorizacion:visita_nueva", args=[persona.pk])).content.decode()
    assert f'data-src="{reverse("biometria:imagen", args=[selfie.pk])}' in pagina
