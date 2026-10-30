"""Datos ficticios para las maquetas de los Sprints 2 y 3.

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
    "GPS de baja precisión": 6, "Fuera de geocerca y falla biométrica": 4, "Seguridad": 2,
}
