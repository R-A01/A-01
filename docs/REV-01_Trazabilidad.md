# REV-01: prueba reproducible de inmutabilidad de recibos

Esta rama de evidencia no modifica `main` ni A01-DEV. No es un candidato completo RC2 ni una autorización de despliegue.

- Adaptador base: [v0.1.7-rc1](https://github.com/R-A01/A-01/commit/d06f5b6356aec905b10040aa48ce3c13affe500a).
- DDL original de REV-01: [instantánea de origen](https://github.com/R-A01/A-01/blob/4e7285135a1da34cc1daffe3db5426dbbb975306/sql/REV-01_receipts_immutability.sql), blob Git `955d63cdad9f201f3078d420f4a515959fbdfd58`; se conserva sin cambios en `sql/`.
- El [script original de ejecución](https://github.com/R-A01/A-01/blob/4e7285135a1da34cc1daffe3db5426dbbb975306/sql/REV-01_ejecucion_laboratorio.sql) enumera el trigger pero no intenta las mutaciones. La nueva prueba completa vive en `tests/rev01/`. No se modificó el original.
- El esquema de referencia, la semilla y los logs completos se conservan en el paquete privado **A01-REV-01-Trazabilidad.zip**. El ejecutor verifica SHA-256 del esquema, la semilla y el adaptador, además del blob Git de la migración y del script original. El manifiesto privado vincula la ejecución con el commit exacto.

En Linux, usar una copia del commit, PostgreSQL 17.12, Python 3.12 y Psycopg 3.2.13 en un entorno de confianza. No se requiere conexión remota ni secreto:

```bash
set -o pipefail
export PG_BIN=/ruta/a/postgresql-17.12/bin
export REV01_SCHEMA=/ruta/al/paquete/inputs/source-ddl.sql
export REV01_FIXTURE=/ruta/al/paquete/inputs/fixture.sql
export REV01_ORIGINAL=/ruta/al/paquete/inputs/REV-01_ejecucion_laboratorio.sql
bash tests/rev01/run.sh 2>&1 | tee rev01_evidence.log
```

El rol normal no propietario debe recibir SQLSTATE 42501 en las mutaciones. Un rol auxiliar exclusivo del clúster desechable debe obtener P0001 y el mensaje exacto de REV-01 para UPDATE y DELETE de `command_receipts`. El trigger existente de auditoría debe rechazar ambas operaciones con 55000. Desde una sesión nueva deben coincidir las filas y los recibos del adaptador (tres éxitos y un rechazo).

No ejecutar en A01-DEV. Este resultado no valida retención o supresión de objetos, ni los controles REV-02 a REV-05.
