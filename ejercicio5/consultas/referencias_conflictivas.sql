-- Mismo evento externo con datos distintos: requiere revisar el soporte de la pasarela.
SELECT medio_pago, referencia_pago, COUNT(*) AS cantidad,
       ARRAY_AGG(id ORDER BY registrado_en, id) AS pagos,
       COUNT(DISTINCT credito_id) AS creditos_distintos,
       COUNT(DISTINCT monto) AS montos_distintos,
       COUNT(DISTINCT fecha_pago) AS fechas_distintas
FROM pagos
WHERE fecha_pago <= CAST(:fecha_corte AS date)
GROUP BY medio_pago, referencia_pago
HAVING COUNT(DISTINCT credito_id) > 1
    OR COUNT(DISTINCT monto) > 1
    OR COUNT(DISTINCT fecha_pago) > 1
ORDER BY medio_pago, referencia_pago;
