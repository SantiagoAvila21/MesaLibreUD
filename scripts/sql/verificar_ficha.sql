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
