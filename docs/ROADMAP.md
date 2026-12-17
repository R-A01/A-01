# Fuente 11 — A01-Development-Roadmap v1.0.0 (Resumen)

**Versión:** 1.0.0  
**Fecha original:** 11 de diciembre de 2026  
**Estado:** Documento Rector Oficial (ratificado el 13/12/2026)  
**Proyecto:** A 01 / ONE

## Propósito

Establecer una hoja de ruta maestra que identifique fases, componentes definidos, implementados y condiciones de avance. Distingue claramente entre documentado, implementado y validado.

## Mapa General de Desarrollo

| Fase | Nombre | Estado (al 17/12/2026) | Criterio de Cierre Principal |
|------|--------|------------------------|------------------------------|
| 01 | Fundamentos e identidad | **Cerrada formalmente** | Especificación oficial de identidad aceptada |
| 02 | Arquitectura de memoria | **En desarrollo** | Continuidad de tarea entre operadores con estado conservado |
| 03 | Roles y capacidades | Borrador | Matriz de capacidades y respaldos probada |
| 04 | Coordinador y orquestación | Borrador | Especificación del coordinador y enrutador v0.2 |
| 05 | Infraestructura central | Pendiente | Persistencia segura (PostgreSQL + Auth + RLS) |
| 06 | Integración de proveedores | Pendiente | Adaptadores operativos con ≥2 proveedores |
| 07 | Prototipo funcional | Pendiente | MVP con handoff real sin pérdida de contexto |
| 08 | Interfaz independiente | Pendiente | AI Work Space (web + Android) |
| 09 | Validación integral | Pendiente | Informe de pruebas de continuidad, seguridad y recuperación |
| 10 | Autonomía operacional | Pendiente | Motor de planificación y ejecución dentro de permisos |

## Subcomponentes Clave (Fases 01-04)

### Fase 01
- F01.1 Identidad unificada ONE — Definido
- F01.2 Arquitectura colectiva — Definido
- F01.3 Independencia de proveedores — Definido
- F01.4 Protocolo de comportamiento — Documentado
- F01.5 Consolidación de principios — Completado

### Fase 02 (activa)
- F02.1 Protocolo de memoria v0.1.0 — Documentado
- F02.2 Clasificación de memorias — Documentado
- F02.3 Esquema de datos — 12 tablas desplegadas en PostgreSQL privado
- F02.4 Versionado y sincronización — Parcial
- F02.5 Permisos de acceso — RLS + FORCE RLS 12/12
- F02.6 Resolución de contradicciones — Corregido localmente
- F02.7 Memory Service — Pendiente de integración
- F02.8 Pruebas de persistencia — 87/87 locales + 17/17 SQL

### Fase 03
Asignación base (dinámica):
- ChatGPT → desarrollo y prototipado
- Claude → arquitectura y revisión
- Gemini → investigación y multimodal
- Grok → análisis y contraste
- Llama → optimización y local

### Fase 04
Subcomponentes para v0.2: clasificación, selección dinámica, pool de presupuesto, reservas, handoff, recuperación, validación.

## Discrepancias Arquitectónicas (resoluciones propuestas)

1. **Coordinador**: Independiente de los modelos (no rotativo).
2. **Persistencia**: Base de datos como fuente operacional; archivos como formatos portables.
3. **Pool de tokens**: Registro lógico y redistribución de tareas (no transferencia literal).
4. **Permisos**: Acceso controlado exclusivamente vía Memory Service.

Estas resoluciones están propuestas y requieren aprobación formal antes de Fase 05.

---

*Documento vivo. Actualizar con cada avance significativo.*
