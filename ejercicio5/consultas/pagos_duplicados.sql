-- Una referencia solo identifica un evento dentro de su canal.
SELECT medio_pago, referencia_pago, monto,
       COUNT(*) AS cantidad,
       ARRAY_AGG(id ORDER BY registrado_en, id) AS pagos,
       COUNT(DISTINCT credito_id) AS creditos_distintos
FROM pagos
WHERE fecha_pago <= CAST(:fecha_corte AS date)
GROUP BY medio_pago, referencia_pago, monto
HAVING COUNT(*) > 1
ORDER BY medio_pago, referencia_pago, monto;
