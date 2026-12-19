#!/usr/bin/env bash
# Optional exact artifact bootstrap; tests run without network after this step.
set -euo pipefail
umask 077
[[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]]
python="${PYTHON_BIN:-python3}"
"$python" -c 'import sys; assert sys.version_info[:2] == (3,12)'
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dir="${1:?Supply a new runtime directory outside the clone}"
[[ "$dir" = /* ]]
root="$(git -C "$here" rev-parse --show-toplevel)"
[[ "$(realpath -m "$dir")" != "$root" && "$(realpath -m "$dir")" != "$root/"* ]]
mkdir -- "$dir"
cd "$dir"
npm pack --ignore-scripts --silent --registry https://registry.npmjs.org --cache "$PWD/npm-cache" '@embedded-postgres/linux-x64@17.12.0-beta.19'
printf '%s\n' 'f9d4f8a45653a6cbebc1f988fcb0f07861723ce76908121bb5ad619ec7269ec9  embedded-postgres-linux-x64-17.12.0-beta.19.tgz' | sha256sum --check --strict
tar -xzf embedded-postgres-linux-x64-17.12.0-beta.19.tgz
base="$PWD/package/native"
for lib in icuuc icudata icui18n; do ln -s "lib$lib.so.60.2" "$base/lib/lib$lib.so.60"; done
"$python" -m pip install --require-hashes --only-binary=:all: --no-deps --target "$PWD/python" -r "$here/requirements-linux-cp312-x86_64.txt"
{
  printf 'export PG_BIN=%q\n' "$base/bin"
  printf 'export LD_LIBRARY_PATH=%q${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}\n' "$base/lib"
  printf 'export PYTHONPATH=%q${PYTHONPATH:+:$PYTHONPATH}\n' "$PWD/python"
} > runtime.env
printf 'Runtime listo: %s/runtime.env\n' "$PWD"
