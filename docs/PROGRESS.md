# Ficha de Avances — Proyecto A 01 (ONE)

**Corte:** 18 de diciembre de 2026  
**Fase activa:** 02 — Arquitectura de memoria  
**Documento rector:** Fuente 11 v1.0.0

## Resumen Ejecutivo

- **Etapa:** Prototipo local v0.1.1-rc2 validado + esquema privado PostgreSQL desplegado (A01-DEV).
- **Fases cerradas:** 1/10 (Fase 01).
- **Pruebas locales F02:** 87/87 PASS.
- **Aserciones SQL (PostgreSQL):** 17/17 PASS.
- **Controles integrales (INT-01 a INT-10):** 0/10 cerrados. Validación parcial, no de producción.
- **F02.3 Protocolo de conexión ONE::local:** PASS (17/12/2026). ONE::cloud en progreso (GitHub Actions: DNS/TCP/TLS PASS; autenticación R2 pendiente).
- **F02.4 Versionado y sincronización:** Criterios de seguimiento definidos. SQL/local PASS en unicidad, CAS, rollback y recibos; adaptador y concurrencia pendientes.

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
  - Rol de diagnóstico `a01_probe_local`.
  - Evidencia: `local-connection-attempt-04.json`.

### 18/12/2026
- F02.3: Verificación GitHub Actions (DNS, TCP, TLS al Session pooler) PASS. Autenticación R2 completa pendiente. Credenciales temporales revocadas.
- F02.4: Tabla de criterios de seguimiento generada (12 criterios). 4 PASS (SQL/local), resto Pendiente. Documento de respaldo creado.

## F02.4 — Criterios de Seguimiento (Versionado y sincronización)

| # | Criterio | Estado | Notas |
|---|----------|--------|-------|
| 01 | Contrato del adaptador de versionado definido | 🟠 Pendiente | Base para implementación |
| 02 | Unicidad de versiones y estados | 🟢 PASS (SQL) | |
| 03 | Compare-and-swap (CAS) correcto | 🟢 PASS (SQL) | Extender a concurrente |
| 04 | Rollback transaccional | 🟢 PASS (SQL) | |
| 05 | Recibos transaccionales (INT-02) | 🟢 PASS (local) | Falta reconciliación post-backup |
| 06 | Idempotencia de operaciones | 🟠 Pendiente | |
| 07 | Concurrencia de sesiones (CAS) | 🟠 Pendiente | ≥2 conexiones reales |
| 08 | Reconciliación de recibos tras restauración | 🟠 Pendiente | |
| 09 | Extensión del contrato a API futura | 🟠 Pendiente | |
| 10 | Adaptador conectado a PostgreSQL real | 🟠 Pendiente | Depende de F02.3 |
| 11 | Integridad bajo fallo y recuperación | 🟠 Pendiente | |
| 12 | Documentación y evidencia en Ficha | 🟠 Pendiente | |

**Leyenda:** 🟢 PASS · 🟠 Pendiente · 🔴 Not Passed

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

1. Completar autenticación R2 en ONE::cloud (GitHub Actions o nodo Dot One).
2. Avanzar contrato del adaptador de versionado (F02.4 #01).
3. Diseñar y ejecutar pruebas de concurrencia e idempotencia.
4. Conectar Memory Service mediante adaptador PostgreSQL con identidad autenticada.
5. Integración real con al menos dos proveedores (datos sintéticos).
6. Revisar y ratificar las 4 discrepancias arquitectónicas.
7. Obtener revisión independiente antes de considerar cierre de F02.

---

*Actualizado a partir de la Ficha de Avances privada y registros del colectivo ONE. Corte 18/12/2026.*
