#!/usr/bin/env bash
set -euo pipefail
umask 077
STATE="$HOME/.local/share/interview-lab/web"
DEST="$STATE/aws-migration"
mkdir -p "$DEST"
chmod 700 "$DEST"
test -s "$STATE/secrets.json"
test -s "$STATE/resume/secrets.json"
"$HOME/.local/bin/kubectl" -n keycloak exec postgres-0 -- pg_dump -U postgres -Fc keycloak > "$DEST/keycloak.dump"
test -s "$DEST/keycloak.dump"
"$HOME/.local/bin/kubectl" -n keycloak exec postgres-0 -- psql -U postgres -d keycloak -At -c 'SELECT (SELECT count(*) FROM realm),(SELECT count(*) FROM user_entity),(SELECT count(*) FROM client);' > "$DEST/source-counts.txt"
cp "$STATE/secrets.json" "$DEST/platform-secrets.json"
cp "$STATE/resume/secrets.json" "$DEST/resume-secrets.json"
chmod 600 "$DEST"/*
echo 'Created private logical DB backup and selected credential state for AWS migration.'
