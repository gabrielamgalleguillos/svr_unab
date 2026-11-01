"""Datos ficticios para las maquetas de los Sprints 0 a 3.

No corresponden a personas reales: los nombres, RUN, teléfonos y ubicaciones son inventados.
Cuando se implementen los sprints, estas pantallas leerán InstanciaControl, Clasificacion,
EnvioNotificacion y VisitaPresencial en lugar de esta lista.
"""

# Reglas del motor de priorización (S3-01). El código queda guardado en Clasificacion.regla_codigo.
REGLAS = {
    "R-01": ("Verificado: identidad y ubicación correctas dentro del horario", "BAJA"),
    "R-02": ("Fuera de la geocerca y falla biométrica", "ALTA"),
    "R-03": ("No verificó dentro de la ventana (30 min de tolerancia)", "ALTA"),
    "R-04": ("Reutilización de enlace o bloqueo por RUN incorrecto", "ALTA"),
    "R-05": ("Fuera de la geocerca, rostro correcto", "MEDIA"),
    "R-06": ("Falla biométrica dentro de la geocerca: revisión manual", "MEDIA"),
    "R-07": ("GPS de baja precisión (más de 100 m)", "MEDIA"),
}

RESULTADOS = {
    "VERIFICADO": "Cumplimiento verificado",
    "ALERTA_GPS_BIOMETRIA": "Fuera de la geocerca y falla biométrica",
    "ALERTA_TIEMPO": "No verificó a tiempo",
    "ALERTA_SEGURIDAD": "Alerta de seguridad",
    "ALERTA_GPS": "Fuera de la geocerca",
    "ALERTA_BIOMETRIA": "Falla biométrica",
    "ALERTA_BAJA_CONFIANZA": "GPS de baja precisión",
}

# id, nombre, RUN, comuna, lat, lon, radio (m), resultado, regla, distancia (m), precisión (m), hora
_CASOS = [
    (1, "PEDRO ANTONIO SOTO VERA", "11.111.111-1", "PUENTE ALTO", -33.6110, -70.5755, 50,
     "ALERTA_GPS_BIOMETRIA", "R-02", 2340, 12, "21:14"),
    (2, "MARÍA JOSÉ CAMPOS RÍOS", "12.222.222-2", "LA FLORIDA", -33.5227, -70.5980, 50,
     "ALERTA_TIEMPO", "R-03", None, None, None),
    (3, "LUIS ALBERTO MUÑOZ PINO", "13.333.333-3", "MAIPÚ", -33.5110, -70.7580, 60,
     "ALERTA_SEGURIDAD", "R-04", None, None, "21:02"),
    (4, "CAMILA ANDREA REYES LAGOS", "14.444.444-4", "RECOLETA", -33.4060, -70.6420, 50,
     "ALERTA_GPS", "R-05", 410, 9, "21:31"),
    (5, "JORGE ESTEBAN NAVARRO DÍAZ", "15.555.555-5", "PEÑALOLÉN", -33.4860, -70.5440, 50,
     "ALERTA_BIOMETRIA", "R-06", 18, 8, "21:07"),
    (6, "ROSA ELENA FUENTES MORA", "16.666.666-6", "QUILICURA", -33.3600, -70.7280, 80,
     "ALERTA_BAJA_CONFIANZA", "R-07", 95, 240, "22:05"),
    (7, "DIEGO IGNACIO PARRA SILVA", "17.777.777-7", "ÑUÑOA", -33.4560, -70.5970, 50,
     "VERIFICADO", "R-01", 11, 6, "21:03"),
    (8, "FRANCISCA BELÉN TORO ARAYA", "18.888.888-8", "SANTIAGO", -33.4490, -70.6610, 50,
     "VERIFICADO", "R-01", 24, 10, "21:20"),
    (9, "MANUEL ENRIQUE ROJAS LEIVA", "19.999.999-9", "SAN BERNARDO", -33.5920, -70.7000, 60,
     "VERIFICADO", "R-01", 7, 5, "21:45"),
    (10, "CLAUDIA PAZ HERRERA CID", "10.101.010-1", "PUDAHUEL", -33.4400, -70.7610, 50,
     "VERIFICADO", "R-01", 30, 14, "22:12"),
    (11, "SEBASTIÁN ANDRÉS GUZMÁN OLIVA", "20.202.020-2", "LA FLORIDA", -33.5400, -70.5850, 50,
     "VERIFICADO", "R-01", 15, 7, "21:38"),
    (12, "VALENTINA SOFÍA CORTÉS BRAVO", "21.212.121-2", "MAIPÚ", -33.4980, -70.7450, 50,
     "VERIFICADO", "R-01", 9, 6, "21:09"),
]

ORDEN_PRIORIDAD = {"ALTA": 0, "MEDIA": 1, "BAJA": 2}


def casos():
    lista = []
    for (id_, nombre, run, comuna, lat, lon, radio, resultado, regla, distancia, precision,
         hora) in _CASOS:
        prioridad = REGLAS[regla][1]
        lista.append({
            "id": id_, "nombre": nombre, "run": run, "comuna": comuna,
            "lat": lat, "lon": lon, "radio": radio,
            "resultado": resultado, "resultado_texto": RESULTADOS[resultado],
            "regla": regla, "regla_texto": REGLAS[regla][0], "prioridad": prioridad,
            "distancia": distancia, "precision": precision, "hora": hora,
        })
    return sorted(lista, key=lambda c: (ORDEN_PRIORIDAD[c["prioridad"]], c["id"]))


def resumen(lista):
    conteo = {"ALTA": 0, "MEDIA": 0, "BAJA": 0}
    for caso in lista:
        conteo[caso["prioridad"]] += 1
    return conteo


# Bitácora de envíos (S2-07, S2-10): cada intento por cada canal es una fila
ENVIOS = [
    ("PEDRO ANTONIO SOTO VERA", "Diaria", [("WHATSAPP", "+569 •••• 1234", "LEIDO", "21:00")]),
    ("MARÍA JOSÉ CAMPOS RÍOS", "Diaria", [("WHATSAPP", "+569 •••• 5521", "FALLIDO", "21:00"),
                                           ("SMS", "+569 •••• 5521", "ENTREGADO", "21:01"),
                                           ("SMS", "+569 •••• 5521", "ENTREGADO", "21:30")]),
    ("LUIS ALBERTO MUÑOZ PINO", "Aleatoria", [("WHATSAPP", "+569 •••• 8810", "LEIDO", "20:58")]),
    ("CAMILA ANDREA REYES LAGOS", "Diaria", [("WHATSAPP", "+569 •••• 0042", "ENTREGADO", "21:00")]),
    ("JORGE ESTEBAN NAVARRO DÍAZ", "Diaria", [("WHATSAPP", "+569 •••• 7710", "FALLIDO", "21:00"),
                                              ("SMS", "+569 •••• 7710", "FALLIDO", "21:01"),
                                              ("CORREO", "j•••••@correo.cl", "ENTREGADO", "21:02")]),
    ("ROSA ELENA FUENTES MORA", "Aleatoria", [("SMS", "+569 •••• 3390", "ENTREGADO", "21:58")]),
    ("DIEGO IGNACIO PARRA SILVA", "Diaria", [("WHATSAPP", "+569 •••• 6601", "LEIDO", "21:00")]),
    ("FRANCISCA BELÉN TORO ARAYA", "Diaria", [("WHATSAPP", "+569 •••• 2218", "LEIDO", "21:00")]),
]

# Indicadores de las últimas dos semanas (S3-05)
DIAS = ["17/10", "18/10", "19/10", "20/10", "21/10", "22/10", "23/10",
        "24/10", "25/10", "26/10", "27/10", "28/10", "29/10", "30/10"]
VERIFICADOS = [14, 15, 15, 16, 15, 17, 16, 17, 18, 17, 18, 18, 19, 18]
ALERTAS = [6, 5, 5, 4, 5, 3, 4, 3, 2, 3, 2, 2, 1, 2]
ALERTAS_POR_TIPO = {
    "Fuera de la geocerca": 14, "No verificó a tiempo": 11, "Falla biométrica": 8,
    "GPS de baja precisión": 6, "Geocerca y biometría": 4, "Seguridad": 2,
}


# --- Sprints 0 y 1: personas, enrolamiento y accesos ----------------------------------

TIPOS_PENA = {"RECLUSION_NOCTURNA": "Reclusión nocturna", "REMISION_CONDICIONAL": "Remisión condicional"}

# id: dirección, tipo de pena, horario de control, estado, canal preferido
_FICHAS = {
    1: ("PASAJE LOS AROMOS 1450", "RECLUSION_NOCTURNA", "22:00", "06:00", "ACTIVA", "WhatsApp"),
    2: ("AVENIDA LA FLORIDA 8820", "RECLUSION_NOCTURNA", "22:00", "06:00", "ACTIVA", "WhatsApp"),
    3: ("CALLE LOS PIONEROS 233", "REMISION_CONDICIONAL", "20:00", "23:00", "ACTIVA", "SMS"),
    4: ("PASAJE EL ROBLE 77", "RECLUSION_NOCTURNA", "22:00", "06:00", "ACTIVA", "WhatsApp"),
    5: ("CALLE LAS CAMELIAS 5120", "RECLUSION_NOCTURNA", "22:00", "06:00", "REVISION_MANUAL", "WhatsApp"),
    6: ("AVENIDA LAS TORRES 940", "REMISION_CONDICIONAL", "21:00", "23:30", "ACTIVA", "Correo electrónico"),
    7: ("CALLE SUECIA 3301", "RECLUSION_NOCTURNA", "22:00", "06:00", "ACTIVA", "WhatsApp"),
    8: ("CALLE SAN DIEGO 1180", "REMISION_CONDICIONAL", "20:00", "23:00", "PENDIENTE_ENROLAMIENTO", "SMS"),
    9: ("PASAJE LOS ESPINOS 615", "RECLUSION_NOCTURNA", "22:00", "06:00", "ACTIVA", "WhatsApp"),
    10: ("AVENIDA SAN PABLO 9050", "RECLUSION_NOCTURNA", "22:00", "06:00", "PENDIENTE_ENROLAMIENTO", "WhatsApp"),
    11: ("CALLE VICUÑA MACKENNA 7400", "REMISION_CONDICIONAL", "21:00", "23:30", "BAJA", "SMS"),
    12: ("PASAJE LAS ACACIAS 128", "RECLUSION_NOCTURNA", "22:00", "06:00", "ACTIVA", "WhatsApp"),
}


def personas():
    lista = []
    for (id_, nombre, run, comuna, lat, lon, radio, *_) in _CASOS:
        direccion, tipo, inicio, fin, estado, canal = _FICHAS[id_]
        lista.append({
            "id": id_, "nombre": nombre, "run": run, "comuna": comuna, "lat": lat, "lon": lon,
            "radio": radio, "direccion": direccion, "tipo_pena": TIPOS_PENA[tipo],
            "inicio": inicio, "fin": fin, "estado": estado, "canal": canal,
            "telefono": f"+569 {5000 + id_ * 37} {1000 + id_ * 113}",
        })
    return lista


# Comparaciones 1:1 de la selfie con la cédula (S1-06) del enrolamiento en revisión manual:
# fecha, distancia, umbral, anti-suplantación (None = no evaluada), coincide, observación
COMPARACIONES = [
    ("27/10 19:42:08", 0.712, 0.68, 0.94, False, "Cédula con reflejo sobre la foto"),
    ("27/10 19:44:31", 0.695, 0.68, 0.91, False, "Distancia sobre el umbral por poco"),
]

MOVIMIENTOS = [
    ("27/10/2026 19:47", "Enrolamiento enviado a revisión manual", "Sistema", "2 comparaciones fallidas"),
    ("27/10/2026 18:05", "Enlace de enrolamiento generado", "admin.casos@svr.test", "Válido por 24 horas"),
    ("26/10/2026 10:22", "Edición", "admin.casos@svr.test", "Campos: telefono, hora_fin_control"),
    ("24/10/2026 16:10", "Alta por CSV", "admin.casos@svr.test", "Lote personas_octubre.csv, fila 5"),
]

# Resultado de un lote de carga masiva (S1-02): fila, RUN, motivo del rechazo
LOTE = {"archivo": "personas_octubre.csv", "total": 14, "aceptadas": 12, "rechazadas": 2,
        "duracion": "16 s (1 dirección por segundo)"}
RECHAZOS = [
    (7, "11.111.111-2", "RUN inválido: el dígito verificador no corresponde"),
    (13, "16.666.666-6", "RUN duplicado: la persona ya está registrada"),
]

# Registro de accesos (S0-07): hora, usuario o token, método y ruta, IP, dispositivo, navegador, código
ACCESOS = [
    ("21:14:05", "Token ···q8Zt", "POST /verificar/…/selfie/", "10.0.12.45", "Celular", "Chrome 131 · Android 14", 200),
    ("21:13:51", "Token ···q8Zt", "GET /verificar/…/", "10.0.12.45", "Celular", "Chrome 131 · Android 14", 200),
    ("19:47:12", "admin.casos@svr.test", "GET /personas/5/", "192.168.1.20", "Computador", "Edge 130 · Windows 11", 200),
    ("19:46:58", "admin.casos@svr.test", "GET /biometria/imagen/31/", "192.168.1.20", "Computador", "Edge 130 · Windows 11", 200),
    ("19:30:02", "carabinero@svr.test", "GET /biometria/imagen/31/", "192.168.1.34", "Computador", "Chrome 131 · Windows 11", 403),
    ("19:29:40", "carabinero@svr.test", "POST /ingresar/", "192.168.1.34", "Computador", "Chrome 131 · Windows 11", 302),
    ("18:05:17", "admin.casos@svr.test", "POST /biometria/personas/5/enlace/", "192.168.1.20", "Computador", "Edge 130 · Windows 11", 200),
    ("18:01:09", "Sin sesión", "POST /ingresar/", "192.168.1.77", "Computador", "Firefox 132 · Ubuntu", 200),
]
