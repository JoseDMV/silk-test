-- LEFT JOIN conserva las cabeceras sin movimientos.
SELECT a.id, a.credito_id, a.tipo_evento, a.fecha_contable, a.estado,
       COUNT(m.id) AS lineas,
       COALESCE(SUM(m.debito), 0) AS total_debito,
       COALESCE(SUM(m.credito), 0) AS total_credito,
       COALESCE(SUM(m.debito - m.credito), 0) AS diferencia
FROM asientos_contables a
LEFT JOIN movimientos_contables m ON m.asiento_id = a.id
WHERE a.asiento_sustituto_id IS NULL AND a.fecha_contable <= CAST(:fecha_corte AS date)
GROUP BY a.id
HAVING COUNT(m.id) < 2
    OR COALESCE(SUM(m.debito), 0) <> COALESCE(SUM(m.credito), 0)
    OR a.estado <> 'confirmado'
ORDER BY a.fecha_contable, a.id;
