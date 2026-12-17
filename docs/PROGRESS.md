# Ficha de Avances — Proyecto A 01 (ONE)

**Corte:** 17 de diciembre de 2026  
**Fase activa:** 02 — Arquitectura de memoria  
**Documento rector:** Fuente 11 v1.0.0

## Resumen Ejecutivo

- **Etapa:** Prototipo local v0.1.1-rc2 validado + esquema privado PostgreSQL desplegado (A01-DEV).
- **Fases cerradas:** 1/10 (Fase 01).
- **Pruebas locales F02:** 87/87 PASS.
- **Aserciones SQL (PostgreSQL):** 17/17 PASS.
- **Controles integrales (INT-01 a INT-10):** 0/10 cerrados. Validación parcial, no de producción.
- **F02.3 Protocolo de conexión ONE::local:** PASS (17/12/2026). ONE::cloud pendiente.

## Hitos Recientes

### 13/12/2026
- Ratificación formal de Fuente 11 y cierre documental de Fase 01 (F01.5).
- Aprobación de reglas críticas P0 (INT-04, INT-06, INT-09) y políticas provisionales.
- Implementación v0.1.1-rc1 (P0) y v0.1.1-rc2 (P1): 87/87 pruebas locales PASS.
- Creación del proyecto Supabase A01-DEV (región São Paulo) y despliegue del esquema `a01_memory` (12 tablas + FORCE RLS).
- Dictamen: validación parcial satisfactoria. Cierre formal de F02 **no concedido**.

### 17/12/2026
- F02.3 — Protocolo de conexión ONE::local: **PASS**.
  - PostgreSQL 17.12 + Psycopg 3.3.10.
  - 12/12 tablas privadas con FORCE RLS.
  - Rol de diagnóstico `a01_probe_local` (NOLOGIN temporal, límites de seguridad).
  - Evidencia: `local-connection-attempt-04.json` (status PASS, client_tls_verified: true).
- Plan refinado aprobado para ONE::cloud (nodo cloud del dot One o alternativa GitHub Actions).
- Observación pendiente: `backend_tls_observed: false` (no acredita cifrado extremo a extremo del tramo pooler-backend).

## Estado de Controles Integrales (INT)

| Control | Estado | Notas |
|---------|--------|-------|
| INT-01 | Parcial avanzado | Migración y conectividad reales; falta reproducibilidad completa y adaptador |
| INT-02 | Parcial | Recibos y CAS locales + SQL; falta concurrencia real |
| INT-03 | Parcial avanzado | RLS sintético PASS; falta JWT y membresías reales |
| INT-04 | Parcial | P0 local PASS; falta política de proveedor y despacho real |
| INT-05 | Parcial | Defensa local; falta adaptadores reales |
| INT-06 | Parcial | P0 local + rechazo de evidencia vacía; falta verificador externo |
| INT-07 | Pendiente | Handoff real entre proveedores |
| INT-08 | Parcial | Rollback SQL; falta backup/recuperación gestionada |
| INT-09 | Parcial | P0 local + cascada SQL; falta registro independiente desplegado |
| INT-10 | Parcial | P1 local; falta tokenización real |

## Próximos Pasos

1. Ejecutar protocolo R2 desde ONE::cloud (identidad `a01_probe_cloud`).
2. Prueba de coexistencia de sesiones (local + cloud).
3. Conectar Memory Service mediante adaptador PostgreSQL con identidad autenticada.
4. Integración real con al menos dos proveedores (datos sintéticos).
5. Revisar y ratificar las 4 discrepancias arquitectónicas.
6. Obtener revisión independiente antes de considerar cierre de F02.

---

*Actualizado a partir de la Ficha de Avances privada y registros del colectivo ONE.*
