# REV-04 · Validación semántica de evidencias

La política se aplica antes de activar una propuesta o resolver un conflicto. Un dict no vacío ya no basta. Una evidencia debe incluir exactamente:

- `type`: `confirmation` o `validation` para confirmar; `resolution` para resolver.
- `verdict`: `supports`. `refutes`, `insufficient_evidence` y `needs_changes` no autorizan esta operación. Este flujo no registra esos veredictos como apoyo ni reemplaza un eventual flujo separado para registrarlos.
- `source`: el actor ya autenticado por el servicio, no un actor elegido por el cliente.
- `timestamp_utc`: fecha y hora válidas con sufijo `Z` o `+00:00`.
- `target`: proyecto, objeto y base de versión; para confirmar, ID de propuesta y número de versión; para resolver, ID del conflicto, versiones izquierda/derecha y estrategia. En ambos casos incluye `content_hash`, SHA-256 del texto UTF-8 exacto que se confirma o guarda.
- `hash`: `sha256:<hex>` del JSON canónico de todos los campos salvo `hash`; usar claves ordenadas, sin espacios, y con escapes ASCII para Unicode. Para `merge` o `manual`, el documento incluye además `resolution_content`. El contenido vinculado es el sobre JSON que persiste el adaptador; para `keep_latest`, es el texto íntegro de la versión seleccionada.

Un hash acredita coincidencia del contenido, no autoría ni veracidad. El servicio sigue siendo responsable de autenticar actor y fuentes, y de decidir quién puede aprobar. Una evidencia inválida devuelve `EVIDENCE_INVALID` sin confirmar ni registrar `supports`; se puede auditar el rechazo. Un éxito histórico sin marca de la nueva política no se devuelve como éxito al reintentar, pero se conserva intacto como hecho histórico. REV-03 sigue prevaleciendo: el tombstone devuelve `SUPPRESSED` antes de ceder al resultado antiguo.

## Laboratorio

```bash
set -o pipefail
PG_BIN=/ruta/a/postgresql/bin REV04_INPUTS=/ruta/al/paquete/inputs \
  bash tests/rev04/run.sh 2>&1 | tee rev04_evidence.log
```

Usar PostgreSQL 17.12, Psycopg 3.2.13 y Python 3.12. El ejecutor obtiene el adaptador histórico de un commit fijo y verifica el SHA-256 de los insumos privados de laboratorio. No necesita credenciales remotas. El resultado acredita la política del adaptador en laboratorio, no el endpoint autenticado de A01-DEV ni RC2 integrado. La evidencia de REV-01 histórica permanece vinculada a su propio commit. 
