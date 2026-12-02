# Evidencia de integración — BD limpia

- Base de datos: `mesalibre_limpia_20261202040501` (turnos existentes al verificar: 2)
- Migraciones aplicadas (reservas): reservas.0001_initial, reservas.0002_turno_cerrado_en
- Turno de prueba: #2 · 2030-02-21 13:31 · 2 cupos
- **Resultado: OK**

## Esperado vs. obtenido

| Verificación | Esperado | Obtenido |
|---|---|---|
| http | `[201, 201, 201, 200, 200, 200, 200]` | `[201, 201, 201, 200, 200, 200, 200]` |
| estados_solicitud | `["CONFIRMADA", "CONFIRMADA", "EN_ESPERA"]` | `["CONFIRMADA", "CONFIRMADA", "EN_ESPERA"]` |
| camila_tras_cancelar | `"CONFIRMADA"` | `"CONFIRMADA"` |
| ultimo_evento_camila | `"CUPO_REASIGNADO"` | `"CUPO_REASIGNADO"` |
| tablero | `{"entregados": 1, "pendientes_retiro": 1, "cupos_libres": 0, "en_espera": 0, "reasignaciones": 1, "cumple_invariante": true}` | `{"entregados": 1, "pendientes_retiro": 1, "cupos_libres": 0, "en_espera": 0, "reasignaciones": 1, "cumple_invariante": true}` |
| sql | `{"reasignaciones": 1, "entregas": 1, "pendientes": 1, "en_espera": 0, "libres": 0, "estado_camila": "CONFIRMADA"}` | `{"reasignaciones": 1, "entregas": 1, "pendientes": 1, "en_espera": 0, "libres": 0, "estado_camila": "CONFIRMADA"}` |
| cupo de Camila liberado por la reserva de Ana | `true` | `true` |

## Consulta SQL verificada (parámetro t = id del turno)

```sql
-- Verificación en base de datos del caso de la ficha (ADR 0001 §14).
-- Parámetro: %(t)s = id del turno. Esperado: reasignaciones=1, entregas=1,
-- pendientes=1, en_espera=0, libres=0, estado_camila='CONFIRMADA'.
SELECT
  (SELECT count(*) FROM reservas_eventoreserva e
     JOIN reservas_reserva r ON r.id = e.reserva_id
    WHERE r.turno_id = %(t)s AND e.tipo = 'CUPO_REASIGNADO')                              AS reasignaciones,
  (SELECT count(*) FROM reservas_entrega en
     JOIN reservas_reserva r ON r.id = en.reserva_id
    WHERE r.turno_id = %(t)s)                                                             AS entregas,
  (SELECT count(*) FROM reservas_reserva WHERE turno_id = %(t)s AND estado = 'CONFIRMADA') AS pendientes,
  (SELECT count(*) FROM reservas_reserva WHERE turno_id = %(t)s AND estado = 'EN_ESPERA')  AS en_espera,
  (SELECT t.cupos_totales - count(r.id) FROM reservas_turno t
     LEFT JOIN reservas_reserva r ON r.turno_id = t.id AND r.estado IN ('CONFIRMADA', 'ENTREGADA')
    WHERE t.id = %(t)s GROUP BY t.cupos_totales)                                          AS libres,
  (SELECT r.estado FROM reservas_reserva r JOIN reservas_estudiante s ON s.id = r.estudiante_id
    WHERE r.turno_id = %(t)s AND s.nombre = 'Camila'
    ORDER BY r.id DESC LIMIT 1)                                                           AS estado_camila;
```

Resultado: `{"reasignaciones": 1, "entregas": 1, "pendientes": 1, "en_espera": 0, "libres": 0, "estado_camila": "CONFIRMADA"}`

## Peticiones y respuestas HTTP

### 1. token admin — `POST /api/v1/auth/token/` → **200** (1272.8 ms)

Petición:
```json
{
  "username": "admin",
  "password": "***"
}
```
Respuesta:
```json
{
  "token": "***"
}
```

### 2. token personal — `POST /api/v1/auth/token/` → **200** (1140.5 ms)

Petición:
```json
{
  "username": "personal",
  "password": "***"
}
```
Respuesta:
```json
{
  "token": "***"
}
```

### 3. token ana — `POST /api/v1/auth/token/` → **200** (1160.7 ms)

Petición:
```json
{
  "username": "ana",
  "password": "***"
}
```
Respuesta:
```json
{
  "token": "***"
}
```

### 4. token bruno — `POST /api/v1/auth/token/` → **200** (1073.3 ms)

Petición:
```json
{
  "username": "bruno",
  "password": "***"
}
```
Respuesta:
```json
{
  "token": "***"
}
```

### 5. token camila — `POST /api/v1/auth/token/` → **200** (1117.8 ms)

Petición:
```json
{
  "username": "camila",
  "password": "***"
}
```
Respuesta:
```json
{
  "token": "***"
}
```

### 6. crear turno (2 cupos) — `POST /api/v1/turnos/` → **201** (113.6 ms)

Petición:
```json
{
  "fecha": "2030-02-21",
  "hora": "13:31",
  "cupos_totales": 2
}
```
Respuesta:
```json
{
  "id": 2,
  "fecha": "2030-02-21",
  "hora": "13:31:00",
  "cupos_totales": 2,
  "estado": "ABIERTO",
  "inicio": "2030-02-21T13:31:00-05:00",
  "admite_solicitudes": true,
  "entregados": 0,
  "pendientes_retiro": 0,
  "cupos_libres": 2,
  "en_espera": 0,
  "cerrado_en": null
}
```

### 7. solicitud de Ana — `POST /api/v1/turnos/2/solicitudes/` → **201** (128.8 ms)

Respuesta:
```json
{
  "id": 1,
  "turno": {
    "id": 2,
    "fecha": "2030-02-21",
    "hora": "13:31:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 1,
    "codigo": "A0001",
    "nombre": "Ana"
  },
  "estado": "CONFIRMADA",
  "solicitada_en": "2026-12-02T04:05:31.937764-05:00",
  "confirmada_en": "2026-12-02T04:05:31.937764-05:00",
  "posicion_en_espera": null
}
```

### 8. solicitud de Bruno — `POST /api/v1/turnos/2/solicitudes/` → **201** (135.1 ms)

Respuesta:
```json
{
  "id": 2,
  "turno": {
    "id": 2,
    "fecha": "2030-02-21",
    "hora": "13:31:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 2,
    "codigo": "A0002",
    "nombre": "Bruno"
  },
  "estado": "CONFIRMADA",
  "solicitada_en": "2026-12-02T04:05:32.074644-05:00",
  "confirmada_en": "2026-12-02T04:05:32.074644-05:00",
  "posicion_en_espera": null
}
```

### 9. solicitud de Camila — `POST /api/v1/turnos/2/solicitudes/` → **201** (101.0 ms)

Respuesta:
```json
{
  "id": 3,
  "turno": {
    "id": 2,
    "fecha": "2030-02-21",
    "hora": "13:31:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 3,
    "codigo": "A0003",
    "nombre": "Camila"
  },
  "estado": "EN_ESPERA",
  "solicitada_en": "2026-12-02T04:05:32.181665-05:00",
  "confirmada_en": null,
  "posicion_en_espera": 1
}
```

### 10. cancelar Ana (1ª vez) — `POST /api/v1/reservas/1/cancelar/` → **200** (98.5 ms)

Respuesta:
```json
{
  "id": 1,
  "turno": {
    "id": 2,
    "fecha": "2030-02-21",
    "hora": "13:31:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 1,
    "codigo": "A0001",
    "nombre": "Ana"
  },
  "estado": "CANCELADA",
  "solicitada_en": "2026-12-02T04:05:31.937764-05:00",
  "confirmada_en": "2026-12-02T04:05:31.937764-05:00",
  "posicion_en_espera": null
}
```

### 11. cancelar Ana (2ª vez) — `POST /api/v1/reservas/1/cancelar/` → **200** (92.7 ms)

Respuesta:
```json
{
  "id": 1,
  "turno": {
    "id": 2,
    "fecha": "2030-02-21",
    "hora": "13:31:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 1,
    "codigo": "A0001",
    "nombre": "Ana"
  },
  "estado": "CANCELADA",
  "solicitada_en": "2026-12-02T04:05:31.937764-05:00",
  "confirmada_en": "2026-12-02T04:05:31.937764-05:00",
  "posicion_en_espera": null
}
```

### 12. estado e historial de Camila — `GET /api/v1/reservas/3/` → **200** (79.8 ms)

Respuesta:
```json
{
  "id": 3,
  "turno": {
    "id": 2,
    "fecha": "2030-02-21",
    "hora": "13:31:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 3,
    "codigo": "A0003",
    "nombre": "Camila"
  },
  "estado": "CONFIRMADA",
  "solicitada_en": "2026-12-02T04:05:32.181665-05:00",
  "confirmada_en": "2026-12-02T04:05:32.290425-05:00",
  "posicion_en_espera": null,
  "historial": [
    {
      "tipo": "SOLICITADA",
      "ocurrido_en": "2026-12-02T04:05:32.187665-05:00",
      "reserva_relacionada": null
    },
    {
      "tipo": "PUESTA_EN_ESPERA",
      "ocurrido_en": "2026-12-02T04:05:32.195251-05:00",
      "reserva_relacionada": null
    },
    {
      "tipo": "CUPO_REASIGNADO",
      "ocurrido_en": "2026-12-02T04:05:32.292426-05:00",
      "reserva_relacionada": 1
    }
  ]
}
```

### 13. retiro de Bruno (1ª vez) — `POST /api/v1/reservas/2/retiro/` → **200** (109.7 ms)

Respuesta:
```json
{
  "id": 2,
  "turno": {
    "id": 2,
    "fecha": "2030-02-21",
    "hora": "13:31:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 2,
    "codigo": "A0002",
    "nombre": "Bruno"
  },
  "estado": "ENTREGADA",
  "solicitada_en": "2026-12-02T04:05:32.074644-05:00",
  "confirmada_en": "2026-12-02T04:05:32.074644-05:00",
  "posicion_en_espera": null
}
```

### 14. retiro de Bruno (2ª vez) — `POST /api/v1/reservas/2/retiro/` → **200** (99.9 ms)

Respuesta:
```json
{
  "id": 2,
  "turno": {
    "id": 2,
    "fecha": "2030-02-21",
    "hora": "13:31:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 2,
    "codigo": "A0002",
    "nombre": "Bruno"
  },
  "estado": "ENTREGADA",
  "solicitada_en": "2026-12-02T04:05:32.074644-05:00",
  "confirmada_en": "2026-12-02T04:05:32.074644-05:00",
  "posicion_en_espera": null
}
```

### 15. tablero del turno — `GET /api/v1/turnos/2/tablero/` → **200** (95.6 ms)

Respuesta:
```json
{
  "turno": {
    "id": 2,
    "fecha": "2030-02-21",
    "hora": "13:31:00",
    "estado": "ABIERTO"
  },
  "cupos_totales": 2,
  "entregados": 1,
  "pendientes_retiro": 1,
  "cupos_libres": 0,
  "en_espera": 0,
  "reasignaciones": 1,
  "cumple_invariante": true,
  "detalle_entregas": [
    {
      "reserva_id": 2,
      "estudiante": {
        "id": 2,
        "codigo": "A0002",
        "nombre": "Bruno"
      },
      "entregada_en": "2026-12-02T04:05:32.563438-05:00"
    }
  ],
  "detalle_pendientes": [
    {
      "reserva_id": 3,
      "estudiante": {
        "id": 3,
        "codigo": "A0003",
        "nombre": "Camila"
      },
      "confirmada_en": "2026-12-02T04:05:32.290425-05:00"
    }
  ],
  "detalle_espera": [],
  "detalle_reasignaciones": [
    {
      "reserva_id": 3,
      "estudiante": {
        "id": 3,
        "codigo": "A0003",
        "nombre": "Camila"
      },
      "cupo_liberado_por_reserva": 1,
      "cupo_liberado_por": {
        "id": 1,
        "codigo": "A0001",
        "nombre": "Ana"
      },
      "ocurrido_en": "2026-12-02T04:05:32.292426-05:00"
    }
  ]
}
```
