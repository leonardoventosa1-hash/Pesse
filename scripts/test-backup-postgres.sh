#!/usr/bin/env bash
# Disposable PostgreSQL cluster. No TCP listener, Supabase project or persistent secrets.
set -euo pipefail
umask 077
bin=$(ls -d /usr/lib/postgresql/*/bin | sort -V | tail -n1)
export PATH="$bin:$PATH"
work=$(mktemp -d /tmp/pesse-test.XXXXXXXX)
export PGHOST="$work" PGUSER=pesse_fixture PGDATABASE=postgres PGPORT=55437
cleanup() {
  pg_ctl -D "$work/db" -m immediate -w stop >/dev/null 2>&1 || true
  rm -rf -- "$work"
}
trap cleanup EXIT
initdb -D "$work/db" --no-locale -E UTF8 --auth-local=trust --auth-host=reject -U "$PGUSER" >/dev/null
pg_ctl -D "$work/db" -o "-k $work -c listen_addresses='' -p $PGPORT" -l "$work/log" -w start
python3 scripts/test-backup-roundtrip.py
