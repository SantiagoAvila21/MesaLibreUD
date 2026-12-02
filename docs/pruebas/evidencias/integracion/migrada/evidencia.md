# Evidencia de integración — BD migrada

- Base de datos: `mesalibre` (turnos existentes al verificar: 23)
- Migraciones aplicadas (reservas): reservas.0001_initial, reservas.0002_turno_cerrado_en
- Turno de prueba: #24 · 2037-09-18 09:55 · 2 cupos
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

### 1. token admin — `POST /api/v1/auth/token/` → **200** (1010.6 ms)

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

### 2. token personal — `POST /api/v1/auth/token/` → **200** (1053.4 ms)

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

### 3. token ana — `POST /api/v1/auth/token/` → **200** (948.6 ms)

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

### 4. token bruno — `POST /api/v1/auth/token/` → **200** (969.3 ms)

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

### 5. token camila — `POST /api/v1/auth/token/` → **200** (1007.3 ms)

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

### 6. crear turno (2 cupos) — `POST /api/v1/turnos/` → **201** (78.7 ms)

Petición:
```json
{
  "fecha": "2037-09-18",
  "hora": "09:55",
  "cupos_totales": 2
}
```
Respuesta:
```json
{
  "id": 24,
  "fecha": "2037-09-18",
  "hora": "09:55:00",
  "cupos_totales": 2,
  "estado": "ABIERTO",
  "inicio": "2037-09-18T09:55:00-05:00",
  "admite_solicitudes": true,
  "entregados": 0,
  "pendientes_retiro": 0,
  "cupos_libres": 2,
  "en_espera": 0,
  "cerrado_en": null
}
```

### 7. solicitud de Ana — `POST /api/v1/turnos/24/solicitudes/` → **201** (84.7 ms)

Respuesta:
```json
{
  "id": 115,
  "turno": {
    "id": 24,
    "fecha": "2037-09-18",
    "hora": "09:55:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 1,
    "codigo": "A0001",
    "nombre": "Ana"
  },
  "estado": "CONFIRMADA",
  "solicitada_en": "2026-12-02T16:52:35.234006-05:00",
  "confirmada_en": "2026-12-02T16:52:35.234006-05:00",
  "posicion_en_espera": null
}
```

### 8. solicitud de Bruno — `POST /api/v1/turnos/24/solicitudes/` → **201** (73.2 ms)

Respuesta:
```json
{
  "id": 116,
  "turno": {
    "id": 24,
    "fecha": "2037-09-18",
    "hora": "09:55:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 2,
    "codigo": "A0002",
    "nombre": "Bruno"
  },
  "estado": "CONFIRMADA",
  "solicitada_en": "2026-12-02T16:52:35.305540-05:00",
  "confirmada_en": "2026-12-02T16:52:35.305540-05:00",
  "posicion_en_espera": null
}
```

### 9. solicitud de Camila — `POST /api/v1/turnos/24/solicitudes/` → **201** (77.7 ms)

Respuesta:
```json
{
  "id": 117,
  "turno": {
    "id": 24,
    "fecha": "2037-09-18",
    "hora": "09:55:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 3,
    "codigo": "A0003",
    "nombre": "Camila"
  },
  "estado": "EN_ESPERA",
  "solicitada_en": "2026-12-02T16:52:35.386831-05:00",
  "confirmada_en": null,
  "posicion_en_espera": 1
}
```

### 10. cancelar Ana (1ª vez) — `POST /api/v1/reservas/115/cancelar/` → **200** (98.7 ms)

Respuesta:
```json
{
  "id": 115,
  "turno": {
    "id": 24,
    "fecha": "2037-09-18",
    "hora": "09:55:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 1,
    "codigo": "A0001",
    "nombre": "Ana"
  },
  "estado": "CANCELADA",
  "solicitada_en": "2026-12-02T16:52:35.234006-05:00",
  "confirmada_en": "2026-12-02T16:52:35.234006-05:00",
  "posicion_en_espera": null
}
```

### 11. cancelar Ana (2ª vez) — `POST /api/v1/reservas/115/cancelar/` → **200** (56.5 ms)

Respuesta:
```json
{
  "id": 115,
  "turno": {
    "id": 24,
    "fecha": "2037-09-18",
    "hora": "09:55:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 1,
    "codigo": "A0001",
    "nombre": "Ana"
  },
  "estado": "CANCELADA",
  "solicitada_en": "2026-12-02T16:52:35.234006-05:00",
  "confirmada_en": "2026-12-02T16:52:35.234006-05:00",
  "posicion_en_espera": null
}
```

### 12. estado e historial de Camila — `GET /api/v1/reservas/117/` → **200** (70.5 ms)

Respuesta:
```json
{
  "id": 117,
  "turno": {
    "id": 24,
    "fecha": "2037-09-18",
    "hora": "09:55:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 3,
    "codigo": "A0003",
    "nombre": "Camila"
  },
  "estado": "CONFIRMADA",
  "solicitada_en": "2026-12-02T16:52:35.386831-05:00",
  "confirmada_en": "2026-12-02T16:52:35.489416-05:00",
  "posicion_en_espera": null,
  "historial": [
    {
      "tipo": "SOLICITADA",
      "ocurrido_en": "2026-12-02T16:52:35.391089-05:00",
      "reserva_relacionada": null
    },
    {
      "tipo": "PUESTA_EN_ESPERA",
      "ocurrido_en": "2026-12-02T16:52:35.397179-05:00",
      "reserva_relacionada": null
    },
    {
      "tipo": "CUPO_REASIGNADO",
      "ocurrido_en": "2026-12-02T16:52:35.497528-05:00",
      "reserva_relacionada": 115
    }
  ]
}
```

### 13. retiro de Bruno (1ª vez) — `POST /api/v1/reservas/116/retiro/` → **200** (83.8 ms)

Respuesta:
```json
{
  "id": 116,
  "turno": {
    "id": 24,
    "fecha": "2037-09-18",
    "hora": "09:55:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 2,
    "codigo": "A0002",
    "nombre": "Bruno"
  },
  "estado": "ENTREGADA",
  "solicitada_en": "2026-12-02T16:52:35.305540-05:00",
  "confirmada_en": "2026-12-02T16:52:35.305540-05:00",
  "posicion_en_espera": null
}
```

### 14. retiro de Bruno (2ª vez) — `POST /api/v1/reservas/116/retiro/` → **200** (53.5 ms)

Respuesta:
```json
{
  "id": 116,
  "turno": {
    "id": 24,
    "fecha": "2037-09-18",
    "hora": "09:55:00",
    "estado": "ABIERTO"
  },
  "estudiante": {
    "id": 2,
    "codigo": "A0002",
    "nombre": "Bruno"
  },
  "estado": "ENTREGADA",
  "solicitada_en": "2026-12-02T16:52:35.305540-05:00",
  "confirmada_en": "2026-12-02T16:52:35.305540-05:00",
  "posicion_en_espera": null
}
```

### 15. tablero del turno — `GET /api/v1/turnos/24/tablero/` → **200** (145.0 ms)

Respuesta:
```json
{
  "turno": {
    "id": 24,
    "fecha": "2037-09-18",
    "hora": "09:55:00",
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
      "reserva_id": 116,
      "estudiante": {
        "id": 2,
        "codigo": "A0002",
        "nombre": "Bruno"
      },
      "entregada_en": "2026-12-02T16:52:35.698002-05:00"
    }
  ],
  "detalle_pendientes": [
    {
      "reserva_id": 117,
      "estudiante": {
        "id": 3,
        "codigo": "A0003",
        "nombre": "Camila"
      },
      "confirmada_en": "2026-12-02T16:52:35.489416-05:00"
    }
  ],
  "detalle_espera": [],
  "detalle_reasignaciones": [
    {
      "reserva_id": 117,
      "estudiante": {
        "id": 3,
        "codigo": "A0003",
        "nombre": "Camila"
      },
      "cupo_liberado_por_reserva": 115,
      "cupo_liberado_por": {
        "id": 1,
        "codigo": "A0001",
        "nombre": "Ana"
      },
      "ocurrido_en": "2026-12-02T16:52:35.497528-05:00"
    }
  ]
}
```
