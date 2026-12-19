#!/usr/bin/env bash
# Launches a new disposable PostgreSQL instance. Never accepts a DSN.
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")"
root="$(git rev-parse --show-toplevel)"
revision="$(git rev-parse HEAD)"
pg_bin="${PG_BIN:?Set PG_BIN to the directory containing PostgreSQL 17.12 initdb, pg_ctl and postgres}"
pg_bin="$(cd "$pg_bin" && pwd)"
python="${PYTHON_BIN:-python3}"
: "${REV01_SCHEMA:?Set REV01_SCHEMA to the private source-ddl.sql}"
: "${REV01_FIXTURE:?Set REV01_FIXTURE to the private fixture.sql}"
: "${REV01_ORIGINAL:?Set REV01_ORIGINAL to the original REV-01_ejecucion_laboratorio.sql}"
export REV01_SCHEMA REV01_FIXTURE REV01_ORIGINAL
export REV01_ROOT="$root"
export PYTHONPATH="$root/src:$root/tests/rev04${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
[[ -x "$pg_bin/postgres" ]] || exit 2
[[ "$("$pg_bin/postgres" --version)" == *" 17.12" ]] || exit 2
git -C "$root" diff --quiet HEAD -- tests/rev01 sql/REV-01_receipts_immutability.sql src/versioning_adapter.py
printf 'Commit exacto del ejecutor: %s\n' "$revision"
lab="$(mktemp -d "${TMPDIR:-/tmp}/a01-rev01.XXXXXX")"
cleanup() {
    local status=$?
    trap - EXIT
    if [[ -f "$lab/data/postmaster.pid" ]]; then
        "$pg_bin/pg_ctl" -D "$lab/data" -m fast -w -t 10 stop >/dev/null || exit 1
    fi
    rm -rf -- "$lab"
    printf 'CLEANUP: clúster desechable detenido; datos de laboratorio retirados.\n'
    exit "$status"
}
trap cleanup EXIT
port="$("$python" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
"$pg_bin/initdb" --no-locale --encoding=UTF8 --auth=trust -D "$lab/data" > "$lab/init.log" 2>&1 || { cat "$lab/init.log"; exit 1; }
"$pg_bin/pg_ctl" -D "$lab/data" -l "$lab/server.log" -o "-h 127.0.0.1 -p $port -c unix_socket_directories=''" -w -t 10 start || { cat "$lab/server.log"; exit 1; }
"$python" -u prueba_rev01.py "$port"
