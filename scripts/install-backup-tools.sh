#!/usr/bin/env bash
set -euo pipefail
# Install only in a disposable runner, without production credentials.
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --max-time 120 -o "$work/cli.tar.gz" https://github.com/supabase/cli/releases/download/v2.48.3/supabase_linux_amd64.tar.gz
printf '%s  %s\n' 1d71e2c3c5a14456c34d2f015e487f9256ac15f2cb70b821337253f2478483cb "$work/cli.tar.gz" | sha256sum -c -
tar -xzf "$work/cli.tar.gz" -C "$work" supabase
sudo install -m 0755 "$work/supabase" /usr/local/bin/supabase
# Pin the official release with native post-quantum key support.
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --max-time 120 -o "$work/age.tar.gz" https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-linux-amd64.tar.gz
printf '%s  %s\n' 63d2f666efd5456eff86c956449ecb322f2b6eb6c5a5af4714ebb318650867cd "$work/age.tar.gz" | sha256sum -c -
tar -xzf "$work/age.tar.gz" -C "$work" age/age age/age-keygen
sudo install -m 0755 "$work/age/age" "$work/age/age-keygen" /usr/local/bin/
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends postgresql-client postgresql
[[ "$(age --version)" == "v1.4.0" ]]
[[ "$(age-keygen --version)" == "v1.4.0" ]]
supabase --version
supabase db dump --help
age --version
docker --version
node --version
python3 --version
pg_dump --version
# Confirm system package versions and quotas before production use.
