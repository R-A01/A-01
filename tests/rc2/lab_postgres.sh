#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")"
root="$(git rev-parse --show-toplevel)"
: "${A01_RC2_INPUTS:?Set A01_RC2_INPUTS to the absolute path of the private inputs directory}"
[[ "$A01_RC2_INPUTS" = /* ]]
git -C "$root" diff --quiet HEAD -- src/versioning_adapter.py tests/rc2 tests/rev01
printf 'Commit exacto del ejecutor: %s\n' "$(git -C "$root" rev-parse HEAD)"
pgbin="$(cd "${PG_BIN:?Point PG_BIN at PostgreSQL 17.12 binaries}" && pwd)"
export PYTHONPATH="$root/src:$root/tests/rev04${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1 A01_RC2_ROOT="$root"
python="${PYTHON_BIN:-python3}"
lab="$(mktemp -d "${TMPDIR:-/tmp}/a01-rc2.XXXXXX")"
cleanup() {
    local status=$?
    trap - EXIT
    if [[ -f "$lab/data/postmaster.pid" ]]; then
        "$pgbin/pg_ctl" -D "$lab/data" -m fast -w -t 10 stop >/dev/null || exit 1
    fi
    rm -rf -- "$lab"
    echo "CLEANUP: clúster detenido y datos de laboratorio retirados."
    exit "$status"
}
trap cleanup EXIT
port="$("$python" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
"$pgbin/initdb" --no-locale --encoding=UTF8 --auth=trust -D "$lab/data" > "$lab/init.log" 2>&1 || { cat "$lab/init.log"; exit 1; }
"$pgbin/pg_ctl" -D "$lab/data" -l "$lab/server.log" -o "-h 127.0.0.1 -p $port -c unix_socket_directories=''" -w -t 10 start || { cat "$lab/server.log"; exit 1; }
case "${1:?Set rev01, rev02 or matrix}" in
    rev01)
        export REV01_ROOT="$root" REV01_SCHEMA="$A01_RC2_INPUTS/source-ddl.sql"
        export REV01_FIXTURE="$A01_RC2_INPUTS/fixture.sql"
        export REV01_ORIGINAL="$A01_RC2_INPUTS/REV-01_ejecucion_laboratorio.sql"
        "$python" -u "$root/tests/rev01/prueba_rev01.py" "$port"
        ;;
    rev02)
        "$python" -u "$root/tests/rc2/prueba_rev02.py" "$port"
        ;;
    matrix)
        "$python" - "$port" <<'PYBOOT'
import os,pathlib,sys,psycopg
base=pathlib.Path(os.environ["A01_RC2_INPUTS"])
opts=dict(host='127.0.0.1',hostaddr='127.0.0.1',port=int(sys.argv[1]),sslmode='disable',autocommit=True)
with psycopg.connect(dbname='postgres', **opts) as conn:
    assert conn.info.server_version == 170012
    print("PostgreSQL",conn.execute("SHOW server_version").fetchone()[0],"| Psycopg",psycopg.__version__)
    conn.execute('CREATE DATABASE a01_f024_disposable')
with psycopg.connect(dbname='a01_f024_disposable', **opts) as conn:
    for name in ('source-ddl.sql','fixture.sql','REV-01_receipts_immutability.sql'):
        conn.execute((base/name).read_text())
PYBOOT
        F024_LOOPBACK_PORT="$port" "$python" -u "$root/tests/rc2/test_contract.py"
        ;;
    *) exit 2;;
esac
