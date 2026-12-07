// QA-02: prueba de carga del pico de verificación con k6.
// Cada iteración es una persona que verifica: abre el enlace, ingresa su RUN, comparte su
// ubicación y sube su selfie. La comparación facial corre en segundo plano (django-q2) y no se
// mide aquí; se mide la respuesta del sitio a cada paso.
//
// Escenarios: el pico esperado del piloto (VUS=20) y un margen de ×5 (VUS=100, OFFSET=100).
// Uso: k6 run -e BASE=http://127.0.0.1:8001 -e TOKENS=ruta\tokens.json -e SELFIE=ruta\selfie.jpg
//      -e VUS=20 -e OFFSET=0 --summary-export resumen_20.json verificacion.js
import http from 'k6/http';
import { check, sleep } from 'k6';
import { SharedArray } from 'k6/data';
import exec from 'k6/execution';

const BASE = __ENV.BASE || 'http://127.0.0.1:8001';
const enlaces = new SharedArray('enlaces', () => JSON.parse(open(__ENV.TOKENS)));
const selfie = open(__ENV.SELFIE, 'b');

// Cada corrida es un escenario: VUS personas a la vez, cada una verifica ITER veces (enlaces nuevos).
// OFFSET indica desde qué enlace del archivo partir, para no repetir enlaces entre corridas.
const VUS = Number(__ENV.VUS || 20);
const ITER = Number(__ENV.ITER || 5);
const OFFSET = Number(__ENV.OFFSET || 0);

export const options = {
  scenarios: {
    verificacion: { executor: 'per-vu-iterations', vus: VUS, iterations: ITER, maxDuration: '10m' },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<2000'],
    checks: ['rate>0.99'],
    // Sin límite propio: solo para que el resumen muestre el tiempo de cada paso.
    'http_req_duration{paso:1_pagina}': ['p(95)<60000'],
    'http_req_duration{paso:2_run}': ['p(95)<60000'],
    'http_req_duration{paso:3_ubicacion}': ['p(95)<60000'],
    'http_req_duration{paso:4_selfie}': ['p(95)<60000'],
    'http_req_duration{paso:5_estado}': ['p(95)<60000'],
  },
};

export default function () {
  // Cada iteración usa un enlace distinto: son de un solo uso.
  const enlace = enlaces[OFFSET + exec.scenario.iterationInTest];
  const url = `${BASE}/verificar/${enlace.token}/`;
  const jar = http.cookieJar();

  const pagina = http.get(url, { tags: { paso: '1_pagina' } });
  check(pagina, { 'página 200': (r) => r.status === 200 });
  const csrf = jar.cookiesForURL(url).csrftoken;
  const cabeceras = { 'X-CSRFToken': csrf, Referer: url };
  sleep(1);

  const run = http.post(url + 'run/', { run: enlace.run }, { headers: cabeceras, tags: { paso: '2_run' } });
  check(run, { 'RUN 200': (r) => r.status === 200 });
  sleep(1);

  const gps = http.post(url + 'ubicacion/', { latitud: '-33.4501', longitud: '-70.6601', precision: '12' },
    { headers: cabeceras, tags: { paso: '3_ubicacion' } });
  check(gps, { 'ubicación 200': (r) => r.status === 200 });
  sleep(2);

  const foto = http.post(url + 'selfie/', { selfie: http.file(selfie, 'selfie.jpg', 'image/jpeg') },
    { headers: cabeceras, tags: { paso: '4_selfie' } });
  check(foto, { 'selfie 200': (r) => r.status === 200 });

  const estado = http.get(url + 'estado/', { tags: { paso: '5_estado' } });
  check(estado, { 'estado 200': (r) => r.status === 200 });
}
