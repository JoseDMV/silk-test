WITH aplicado AS (
    SELECT ap.cargo_id, SUM(ap.importe_aplicado) AS importe
    FROM aplicaciones_pago ap JOIN pagos p ON p.id = ap.pago_id
    WHERE p.fecha_pago <= CAST(:fecha_corte AS date)
    GROUP BY ap.cargo_id
), auxiliar AS (
    SELECT g.credito_id, SUM(g.importe - COALESCE(ap.importe, 0)) AS saldo
    FROM cargos g LEFT JOIN aplicado ap ON ap.cargo_id = g.id
    WHERE g.concepto = 'capital' AND g.fecha_causacion <= CAST(:fecha_corte AS date)
    GROUP BY g.credito_id
), mayor AS (
    SELECT a.credito_id, SUM(m.debito - m.credito) AS saldo
    FROM asientos_contables a JOIN movimientos_contables m ON m.asiento_id = a.id
    WHERE a.fecha_contable <= CAST(:fecha_corte AS date) AND a.estado = 'confirmado'
      AND a.asiento_sustituto_id IS NULL
      AND m.codigo_cuenta IN ('140805', '140810', '140815', '140820', '140825')
    GROUP BY a.credito_id
)
SELECT c.id AS credito_id, COALESCE(ax.saldo, 0) AS saldo_auxiliar,
       COALESCE(my.saldo, 0) AS saldo_mayor,
       COALESCE(ax.saldo, 0) - COALESCE(my.saldo, 0) AS diferencia
FROM creditos c
LEFT JOIN auxiliar ax ON ax.credito_id = c.id
LEFT JOIN mayor my ON my.credito_id = c.id
WHERE c.fecha_desembolso <= CAST(:fecha_corte AS date)
  AND COALESCE(ax.saldo, 0) <> COALESCE(my.saldo, 0)
ORDER BY c.id;
