# REV-03: reintentos después de supresión

Con un tombstone visible para el ámbito autenticado, proponer, confirmar, actualizar por CAS y resolver conflictos devuelven `SUPPRESSED` antes de consultar la respuesta histórica de idempotencia. Esto incluye la misma clave exitosa, una clave nueva, la misma clave con valores distintos y la indisponibilidad del control externo. La confirmación resuelve primero la identidad del objeto a partir de la propuesta. El rechazo no agrega versiones, validaciones, cambios de estado ni nuevos recibos. La consulta directa de metadatos de auditoría no forma parte de este cambio.

Sin tombstone, un éxito histórico solo puede devolverse con la comprobación externa vigente; si no hay comprobación se devuelve `SUPPRESSION_CHECK_UNAVAILABLE`. El servicio sigue siendo responsable de reconciliar el registro independiente y mantener el control hasta el commit. Este candidato no conecta ese registro ni autoriza cambios de DDL o privilegios en A01-DEV.

## Reproducción

Sobre un clon del commit, con PostgreSQL 17.12 local, Python 3.12 y Psycopg 3.2.13:

```bash
set -o pipefail
PG_BIN=/ruta/a/postgresql/bin REV03_INPUTS=/ruta/al/paquete/inputs \
  bash tests/rev03/run.sh 2>&1 | tee rev03_evidence.log
```

El directorio privado `inputs` contiene el esquema de referencia, los datos sintéticos y la migración REV-01. El ejecutor verifica sus hashes y crea su propio clúster desechable de loopback. No se conecta a A01-DEV ni necesita credenciales. Es una corrección parcial candidata para RC2, no una liberación de RC2 integrado.
