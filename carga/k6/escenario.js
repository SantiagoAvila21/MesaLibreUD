// Escenario del ensayo de escalamiento (Fase 5a, ADR 0001 §16).
//
// Modelo ABIERTO (constant-arrival-rate): llegan TASA operaciones por segundo
// durante DURACION, independientemente de lo que tarde el servidor; así los dos
// niveles de demanda son comparables entre capacidades.
//
// Mezcla: 80 % lectura / 20 % escritura.
//   Lecturas:  GET /turnos/ (40 %) · GET /reservas/ propias (25 %) · GET tablero (15 %)
//   Escrituras (20 %): solicitar cupo, cancelar o registrar retiro, según el
//   estado que conoce cada usuario virtual. 409 es una respuesta de negocio
//   esperada (p. ej. ya tiene una solicitud activa), no un error.
//
// Variables: BASE_URL, TASA (op/s), DURACION (p. ej. 2m), DATOS (JSON de
// `manage.py preparar_carga`), ETIQUETA (nombre de la ejecución).
import http from 'k6/http';
import { check } from 'k6';
import { Counter, Rate } from 'k6/metrics';

const datos = JSON.parse(open(__ENV.DATOS || '/carga/datos.json'));
const BASE = `${__ENV.BASE_URL}/api/v1`;
const TASA = parseInt(__ENV.TASA || '20', 10);
const DURACION = __ENV.DURACION || '2m';
const ETIQUETA = __ENV.ETIQUETA || 'ensayo';

export const options = {
  insecureSkipTLSVerify: true, // certificado autofirmado del sandbox
  discardResponseBodies: false,
  scenarios: {
    mezcla: {
      executor: 'constant-arrival-rate',
      rate: TASA,
      timeUnit: '1s',
      duration: DURACION,
      preAllocatedVUs: Math.min(TASA * 2, 200),
      maxVUs: 250,
    },
  },
  thresholds: {
    // Objetivo medible (SLO del ensayo): p95 < 300 ms y < 1 % de errores.
    'http_req_duration{tipo:lectura}': ['p(95)<300'],
    'http_req_duration{tipo:escritura}': ['p(95)<300'],
    http_req_failed: ['rate<0.01'],
  },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

// Solo 5xx, 4xx inesperados y fallos de red cuentan como error.
http.setResponseCallback(http.expectedStatuses(200, 201, 409));

const conflictos = new Counter('conflictos_negocio');
const errores = new Rate('errores_inesperados');

// Estado local de cada usuario virtual: turno -> {id, estado} de su reserva.
const reservas = {};

function cabeceras(token, tipo, op) {
  return { headers: { Authorization: `Token ${token}` }, tags: { tipo, op } };
}

function registrar(res, esperados) {
  const ok = esperados.includes(res.status);
  errores.add(!ok);
  if (res.status === 409) conflictos.add(1);
  check(res, { 'código esperado': () => ok });
  return ok;
}

export default function () {
  const token = datos.estudiantes[(__VU - 1) % datos.estudiantes.length];
  const turno = datos.turnos[Math.floor(Math.random() * datos.turnos.length)];
  const r = Math.random();

  // ---------------- Lecturas (80 %) ----------------
  if (r < 0.40) {
    registrar(http.get(`${BASE}/turnos/`, cabeceras(token, 'lectura', 'listar_turnos')), [200]);
    return;
  }
  if (r < 0.65) {
    registrar(http.get(`${BASE}/reservas/`, cabeceras(token, 'lectura', 'mis_reservas')), [200]);
    return;
  }
  if (r < 0.80) {
    registrar(http.get(`${BASE}/turnos/${turno}/tablero/`, cabeceras(datos.personal, 'lectura', 'tablero')), [200]);
    return;
  }

  // ---------------- Escrituras (20 %) ----------------
  const mia = reservas[turno];
  if (!mia) {
    const res = http.post(`${BASE}/turnos/${turno}/solicitudes/`, null, cabeceras(token, 'escritura', 'solicitar'));
    registrar(res, [201, 409]);
    if (res.status === 201) reservas[turno] = { id: res.json('id'), estado: res.json('estado') };
    else if (res.status === 409 && res.json('reserva_id')) reservas[turno] = { id: res.json('reserva_id'), estado: '?' };
    return;
  }
  if (mia.estado === 'ENTREGADA') {
    registrar(http.get(`${BASE}/reservas/${mia.id}/`, cabeceras(token, 'lectura', 'detalle')), [200]);
    return;
  }
  if (Math.random() < 0.3) {
    // El personal registra el retiro (409 si la reserva aún está en espera).
    const res = http.post(`${BASE}/reservas/${mia.id}/retiro/`, null, cabeceras(datos.personal, 'escritura', 'retiro'));
    registrar(res, [200, 409]);
    if (res.status === 200) mia.estado = 'ENTREGADA';
    return;
  }
  const res = http.post(`${BASE}/reservas/${mia.id}/cancelar/`, null, cabeceras(token, 'escritura', 'cancelar'));
  registrar(res, [200, 409]);
  if (res.status === 200) delete reservas[turno];
  else if (res.status === 409) mia.estado = 'ENTREGADA'; // ya retirada o expirada: no insistir
}

export function handleSummary(data) {
  const m = data.metrics;
  const val = (nombre, campo) => (m[nombre] && m[nombre].values[campo] !== undefined ? m[nombre].values[campo] : null);
  const resumen = {
    etiqueta: ETIQUETA,
    tasa_objetivo: TASA,
    duracion: DURACION,
    peticiones: val('http_reqs', 'count'),
    ops_por_segundo: val('http_reqs', 'rate'),
    p95_ms: val('http_req_duration', 'p(95)'),
    p95_lectura_ms: val('http_req_duration{tipo:lectura}', 'p(95)'),
    p95_escritura_ms: val('http_req_duration{tipo:escritura}', 'p(95)'),
    p99_ms: val('http_req_duration', 'p(99)'),
    mediana_ms: val('http_req_duration', 'med'),
    tasa_errores: val('http_req_failed', 'rate'),
    conflictos_409: val('conflictos_negocio', 'count'),
    iteraciones_perdidas: val('dropped_iterations', 'count') || 0,
    vus_max: val('vus_max', 'max'),
    umbrales: Object.fromEntries(
      Object.entries(m).filter(([, v]) => v.thresholds).map(([k, v]) => [k, Object.values(v.thresholds).every((t) => t.ok)])
    ),
  };
  return {
    stdout: JSON.stringify(resumen, null, 2) + '\n',
    [`/carga/resultados/${ETIQUETA}.json`]: JSON.stringify(resumen, null, 2),
  };
}
