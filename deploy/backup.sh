#!/usr/bin/env bash
set -euo pipefail
[[ "${1:-}" == "--writes-stopped" ]] || { echo "Stop backend and reminders first; pass --writes-stopped." >&2; exit 1; }
: "${AGE_RECIPIENT:?Set AGE_RECIPIENT to your backup public key}"
: "${BACKUP_DIR:?Set BACKUP_DIR to a private backup directory}"
cd "$(dirname "$0")"
umask 077
mkdir -p "$BACKUP_DIR"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
compose=(docker compose -f compose.production.yaml)
"${compose[@]}" exec -T postgres sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' | age -r "$AGE_RECIPIENT" > "$BACKUP_DIR/$stamp.database.dump.age"
"${compose[@]}" run --rm --no-deps -T backend tar -C /data/vault -cf - . | age -r "$AGE_RECIPIENT" > "$BACKUP_DIR/$stamp.vault.tar.age"
echo "Encrypted backup created. Store the encryption key separately and test restoration."
