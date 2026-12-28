WITH aplicado AS (
    SELECT ap.cargo_id, SUM(ap.importe_aplicado) AS importe
    FROM aplicaciones_pago ap
    JOIN pagos p ON p.id = ap.pago_id
    WHERE p.fecha_pago <= CAST(:fecha_corte AS date)
    GROUP BY ap.cargo_id
), pendientes AS (
    SELECT g.credito_id, g.fecha_exigibilidad,
           g.importe - COALESCE(a.importe, 0) AS saldo
    FROM cargos g
    LEFT JOIN aplicado a ON a.cargo_id = g.id
    WHERE g.fecha_causacion <= CAST(:fecha_corte AS date)
      AND g.fecha_exigibilidad < CAST(:fecha_corte AS date)
)
SELECT c.id AS credito_id, c.estado,
       MIN(p.fecha_exigibilidad) AS primer_vencimiento_pendiente,
       CAST(:fecha_corte AS date) - MIN(p.fecha_exigibilidad) AS dias_mora,
       SUM(p.saldo) AS importe_vencido_reconocido
FROM creditos c
JOIN pendientes p ON p.credito_id = c.id AND p.saldo > 0
WHERE c.estado = 'al_dia'
GROUP BY c.id
HAVING CAST(:fecha_corte AS date) - MIN(p.fecha_exigibilidad) > 30
ORDER BY dias_mora DESC, c.id;
