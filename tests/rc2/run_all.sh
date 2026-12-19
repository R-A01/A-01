#!/usr/bin/env bash
set -euo pipefail
umask 077
root="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
: "${PG_BIN:?Set PG_BIN to PostgreSQL 17.12 bin directory}"
: "${A01_RC2_INPUTS:?Set A01_RC2_INPUTS to private fixture directory}"
: "${A01_RC2_EVIDENCE:?Set A01_RC2_EVIDENCE to a new directory outside the clone}"
[[ "$A01_RC2_INPUTS" = /* && "$A01_RC2_EVIDENCE" = /* ]]
[[ "$(realpath -m "$A01_RC2_EVIDENCE")" != "$root" && "$(realpath -m "$A01_RC2_EVIDENCE")" != "$root/"* ]]
[[ -z "$(git -C "$root" status --porcelain)" ]] || { echo "Require a clean clone"; exit 2; }
revision="$(git -C "$root" rev-parse HEAD)"
[[ "$("$PG_BIN/postgres" --version)" == *" 17.12" ]]
python="${PYTHON_BIN:-python3}"
export PYTHONPATH="$root/src${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
unset REV04_BASELINE
"$python" - <<'PYVER'
import sys, psycopg
assert sys.version_info[:2] == (3,12)
assert psycopg.__version__ == "3.2.13"
PYVER
(cd "$A01_RC2_INPUTS" && sha256sum --check --strict "$root/tests/rc2/inputs.sha256")
mkdir -- "$A01_RC2_EVIDENCE"
run_case() {
  local name="$1"; shift
  printf 'Ejecutando %s en %s\n' "$name" "$revision"
  { printf 'revision=%s\n' "$revision"; "$@"; } >"$A01_RC2_EVIDENCE/$name.log" 2>&1
  printf '%s PASS\n' "$name"
}
run_case unit "$python" -m unittest discover -s "$root/tests" -v
run_case matrix bash "$root/tests/rc2/lab_postgres.sh" matrix
run_case REV-01 bash "$root/tests/rc2/lab_postgres.sh" rev01
run_case REV-02 bash "$root/tests/rc2/lab_postgres.sh" rev02
run_case REV-03 env REV03_INPUTS="$A01_RC2_INPUTS" bash "$root/tests/rev03/run.sh"
run_case REV-04 env REV04_INPUTS="$A01_RC2_INPUTS" bash "$root/tests/rev04/run.sh"
[[ -z "$(git -C "$root" status --porcelain)" ]]
"$python" "$root/tests/rc2/summarize.py" "$root" "$revision" "$A01_RC2_INPUTS" "$A01_RC2_EVIDENCE"
