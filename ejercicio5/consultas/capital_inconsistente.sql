WITH aplicado AS (
    SELECT ap.cargo_id, SUM(ap.importe_aplicado) AS importe
    FROM aplicaciones_pago ap
    JOIN pagos p ON p.id = ap.pago_id
    WHERE p.fecha_pago <= CAST(:fecha_corte AS date)
    GROUP BY ap.cargo_id
)
SELECT c.id AS credito_id, c.monto_aprobado, c.saldo_capital AS saldo_registrado,
       COALESCE(SUM(g.importe), 0) AS capital_cargado,
       COALESCE(SUM(a.importe), 0) AS capital_aplicado,
       COALESCE(SUM(g.importe - COALESCE(a.importe, 0)), 0) AS saldo_calculado
FROM creditos c
LEFT JOIN cargos g ON g.credito_id = c.id AND g.concepto = 'capital'
    AND g.fecha_causacion <= CAST(:fecha_corte AS date)
LEFT JOIN aplicado a ON a.cargo_id = g.id
WHERE c.fecha_desembolso <= CAST(:fecha_corte AS date)
GROUP BY c.id
HAVING c.monto_aprobado <> COALESCE(SUM(g.importe), 0)
    OR c.saldo_capital <> COALESCE(SUM(g.importe - COALESCE(a.importe, 0)), 0)
    OR BOOL_OR(COALESCE(a.importe, 0) > g.importe)
ORDER BY c.id;
