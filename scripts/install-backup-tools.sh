#!/usr/bin/env bash
set -euo pipefail
# Install only in a disposable runner, without production credentials.
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --max-time 120 -o "$work/cli.tar.gz" https://github.com/supabase/cli/releases/download/v2.48.3/supabase_linux_amd64.tar.gz
printf '%s  %s\n' 1d71e2c3c5a14456c34d2f015e487f9256ac15f2cb70b821337253f2478483cb "$work/cli.tar.gz" | sha256sum -c -
tar -xzf "$work/cli.tar.gz" -C "$work" supabase
sudo install -m 0755 "$work/supabase" /usr/local/bin/supabase
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends age postgresql-client postgresql
supabase --version
supabase db dump --help
age --version
docker --version
node --version
python3 --version
pg_dump --version
# Confirm system package versions and quotas before production use.
