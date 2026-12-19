#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")"
root="$(git rev-parse --show-toplevel)"
: "${REV03_INPUTS:?Set REV03_INPUTS to the absolute path of the private inputs directory}"
[[ "$REV03_INPUTS" = /* ]]
git -C "$root" diff --quiet HEAD -- src/versioning_adapter.py tests/rev03
printf 'Commit exacto del ejecutor: %s\n' "$(git -C "$root" rev-parse HEAD)"
pgbin="$(cd "${PG_BIN:?Point PG_BIN at PostgreSQL 17.12 binaries}" && pwd)"
export PYTHONPATH="$root/src:$root/tests/rev04${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
python="${PYTHON_BIN:-python3}"
lab="$(mktemp -d "${TMPDIR:-/tmp}/a01-rev03.XXXXXX")"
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
"$python" -u prueba_rev03.py "$port"
