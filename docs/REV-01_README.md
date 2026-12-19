# REV-01 — Inmutabilidad de recibos
## Implementación

**Fecha:** 19 de diciembre de 2026  
**Candidato objetivo:** v0.1.7-rc2  
**Estado:** Script SQL preparado. Pendiente de ejecución y evidencia.

### Archivos
- `sql/REV-01_receipts_immutability.sql`

### Qué hace
1. Crea la función `a01_memory.prevent_receipt_mutation()`.
2. Crea el trigger `trg_receipts_immutable` que impide `UPDATE` y `DELETE` en `command_receipts`.
3. Incluye comentarios para la revocación de privilegios.

### Prueba de aceptación
Los intentos de UPDATE y DELETE deben fallar con el mensaje `Receipts are immutable (REV-01)`.

*REV-01 — F02.4 — 19/12/2026*
