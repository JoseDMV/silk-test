-- Se agrega cada relación antes de unirlas para evitar multiplicar importes.
WITH aplicado AS (
    SELECT pago_id, SUM(importe_aplicado) AS importe
    FROM aplicaciones_pago GROUP BY pago_id
), libro AS (
    SELECT asiento_id, SUM(debito) AS debe, SUM(credito) AS haber,
           SUM(CASE WHEN codigo_cuenta = '111505' THEN debito - credito ELSE 0 END) AS bancos
    FROM movimientos_contables GROUP BY asiento_id
)
SELECT p.id AS pago_id, p.credito_id, p.asiento_id, p.monto,
       COALESCE(ap.importe, 0) AS total_aplicado,
       COALESCE(l.debe, 0) AS total_debito,
       COALESCE(l.haber, 0) AS total_credito,
       COALESCE(l.bancos, 0) AS entrada_bancos
FROM pagos p
LEFT JOIN aplicado ap ON ap.pago_id = p.id
LEFT JOIN asientos_contables a ON a.id = p.asiento_id
LEFT JOIN libro l ON l.asiento_id = p.asiento_id
WHERE p.fecha_pago <= CAST(:fecha_corte AS date)
  AND (p.monto <> COALESCE(ap.importe, 0)
    OR p.monto <> COALESCE(l.debe, 0)
    OR p.monto <> COALESCE(l.haber, 0)
    OR p.monto <> COALESCE(l.bancos, 0)
    OR a.estado IS DISTINCT FROM 'confirmado'
    OR a.asiento_sustituto_id IS NOT NULL
    OR a.tipo_evento NOT IN ('recaudo', 'ajuste'))
ORDER BY p.fecha_pago, p.id;
