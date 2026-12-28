# Catálogo contable de la demostración

El enunciado utiliza el término PUC. Para el caso financiero de la demo se utiliza un
subconjunto del CUIF de la SFC: la entidad explica que este catálogo sustituyó el PUC
financiero de la Resolución 3600 de 1988. No se mezclan códigos del PUC comercial con
códigos financieros.

Fuentes consultadas el 27 de diciembre de 2026; selección ampliada el 28 de diciembre de 2026:

- [Página oficial de catálogos de la SFC](https://www.superfinanciera.gov.co/publicaciones/19210/normativanormativa-generalplan-unico-de-cuenta-puc-19210/).
- [Documento del catálogo oficial, archivo catalogounico.docx](https://www.superfinanciera.gov.co/loader.php?idFile=1011029&lFuncion=descargar&lServicio=Tools2&lTipo=descargas).
- [Explicación de la SFC sobre la sustitución del PUC por CUIF](https://www.superfinanciera.gov.co/publicaciones/10086443/normativanormativa-generalboletin-juridico-superintendencia-financieraboletin-juridico-numero-relacion-de-conceptosfondos-de-inversion-colectiva-fic-valoracion-de-inversiones-emisores-extranjeroscuentas-bancarias-abandonadas-inactivas-no-son-objeto-de-prescripcion-extintiva-10086443/).

El subconjunto reproducible se encuentra en
[datos_iniciales/cuentas_contables.json](../datos_iniciales/cuentas_contables.json), con
códigos y denominaciones obtenidos del documento oficial.

| Cuenta | Uso en la demo | Naturaleza |
| --- | --- | --- |
| 111505 | Bancos nacionales: salida del desembolso y entrada de recaudos bancarios. | Débito, activo. |
| 140805 / 140810 / 140815 / 140820 / 140825 | Capital de cartera de consumo clasificado A / B / C / D / E. | Débito, activo. |
| 160520 / 160522 / 160524 / 160526 / 160528 | Intereses por cobrar de consumo clasificados A / B / C / D / E. | Débito, activo. |
| 163705 / 163710 / 163715 / 163720 / 163725 | Pagos por cuenta de clientes de consumo, A / B / C / D / E: recuperaciones de seguros y costas previamente reconocidos. | Débito, activo. |
| 410204 | Ingresos por créditos de consumo. | Crédito, ingreso. |
| 410238 | Ingresos moratorios de consumo. | Crédito, ingreso. |
| 110505 | Efectivo. | Débito, activo. |
| 253705 | Primas recaudadas por pagar a aseguradoras. | Crédito, pasivo. |

Para el desembolso se usan bancos y la cuenta de capital de la categoría evaluada.
Las demás cuentas respaldan la causación y el recaudo; cargarlas no registra
movimientos ni cobra cargos adicionales al cliente.

Esta es una selección para explicar el ejercicio, no una implementación integral del
reporte regulatorio ni del catálogo completo de una entidad. Los cambios de clasificación
y las reglas de deterioro se tratarán por separado; no se deduce el riesgo A–E de un
porcentaje arbitrario ni del scoring de forma automática.
