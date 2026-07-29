#!/usr/bin/env sh
set -eu

ENV_FILE=.env.production
docker compose --env-file "$ENV_FILE" -f compose.prod.yml exec -T -e BACKUP_DIR=/backups app python scripts/backup_database.py
find backups -type f -name 'reputation_mvp_*.db' -mtime +30 -delete
