# Deployment guide

The Compose configuration is a deployment starting point. Validate it in an isolated environment before handling real financial information. Docker and public TLS issuance were unavailable during the review.

## Prepare

Use a Linux host with Docker Compose, a DNS name pointing to the host, and ports 80 and 443 available to Caddy. Configure a private, encrypted disk for both Docker volumes. PostgreSQL data and application metadata are not encrypted by the application. Enable host or managed-volume encryption and verify it independently.

From the `deploy` directory, copy the examples to private files.

```bash
cp backend.production.env.example backend.production.env
cp postgres.production.env.example postgres.production.env
export FINPASS_DOMAIN=finpass.example.com
```

Replace every placeholder. Set different random passwords for `POSTGRES_PASSWORD` and `FINPASS_APP_PASSWORD`. Put the URL-encoded application password in `DATABASE_URL`. Set the public HTTPS origin in `FRONTEND_ORIGINS` and `APP_PUBLIC_URL`. Generate a Fernet key with the command in the root README and store it in a secrets manager. Configure real SMTP with STARTTLS. Leave the OpenAI settings empty unless the provider is approved for the intended data. Restrict access to the environment files and inject secrets through your deployment platform where possible.

Create `postgres-certs/ca.crt`, `postgres-certs/server.crt` and `postgres-certs/server.key`. The server certificate must be signed by the CA and contain the DNS name `postgres` in its subject alternative names. Ensure the PostgreSQL container user can read the private key and that its permissions satisfy PostgreSQL, typically mode 0600 with the PostgreSQL user as owner. Keep the CA private key outside the deployment. On hosts where bind mounts cannot preserve permissions, use a managed secret mount with appropriate ownership.

## Migrate and start

Run these commands from `deploy`.

```bash
docker compose -f compose.production.yaml build backend frontend reminders
docker compose -f compose.production.yaml up -d postgres
```

The database initialization script creates the restricted runtime role on a fresh volume. For an existing database, have the DBA provision that role and its schema access first. The bootstrap database owner is reserved for migrations.

Set `DATABASE_URL` in the shell through your secrets manager to the migration-owner URL, using the owner password and the `postgres` hostname. The migration container still verifies the database certificate using `DATABASE_TLS_CA`.

```bash
docker compose -f compose.production.yaml run --rm -e DATABASE_URL backend python -m alembic upgrade head
unset DATABASE_URL
docker compose -f compose.production.yaml exec -T postgres sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < runtime-grants.sql
docker compose -f compose.production.yaml up -d
```

The runtime role receives only insert and select privileges on `security_events`. Run the grants script after every migration and review privileges when adding tables. The owner can change database objects, so restrict and monitor owner access. Check `https://YOUR_DOMAIN/api/v1/health`, email delivery, login, uploads and permission revocation before opening access. Caddy obtains and renews public certificates when DNS and network access permit.

## Backup and recovery

Install the `age` CLI on the host. Stop all writers before taking a consistent database and vault backup. Set `AGE_RECIPIENT` to the backup public key and `BACKUP_DIR` to an absolute private directory outside the repository.

```bash
docker compose -f compose.production.yaml stop gateway backend reminders
export AGE_RECIPIENT='YOUR_AGE_PUBLIC_KEY'
export BACKUP_DIR='/private/finpass-backups'
bash backup.sh --writes-stopped
docker compose -f compose.production.yaml up -d
```

Keep the age private key, the Fernet key and database credentials in separate protected recovery storage. Backups contain a PostgreSQL custom-format dump and a vault tar archive, each encrypted with age. Copy backups to protected off-host storage and test restoration regularly.

Restore into an isolated deployment with a fresh database and an empty vault volume. Choose a unique Compose project name and confirm its volumes do not already exist. The following example runs from `deploy` and starts only PostgreSQL. Set the paths to your protected backups and age identity file.

```bash
project=finpass-restore-check
set -o pipefail
docker compose -p "$project" -f compose.production.yaml up -d postgres
# Wait for PostgreSQL to become healthy before continuing.
age -d -i /private/age-identity.txt /private/backup.database.dump.age |
  docker compose -p "$project" -f compose.production.yaml exec -T postgres sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore --exit-on-error --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
age -d -i /private/age-identity.txt /private/backup.vault.tar.age |
  docker compose -p "$project" -f compose.production.yaml run --rm --no-deps -T backend tar -C /data/vault -xf -
docker compose -p "$project" -f compose.production.yaml exec -T postgres sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < runtime-grants.sql
```

Restore the matching Fernet key, run migrations and grants, then verify document hashes and access boundaries in the isolated environment. Never restore over a running environment. The backup script requires an operator to stop writers and does not provide point-in-time recovery.

## Operational requirements

Add monitoring, rate-limit and trusted-proxy review, secret rotation, retention controls, vulnerability scanning and an independent security assessment. Use a managed key service and encrypted volumes as appropriate. Configure alerting for failed mail and background processing. The supplied deployment has no live institution integrations or regulatory certification.
