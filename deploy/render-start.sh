#!/bin/sh
set -eu
mkdir -p /data/vault
chown finpass:finpass /data /data/vault
exec gosu finpass sh -c 'python -m alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --no-access-log'
