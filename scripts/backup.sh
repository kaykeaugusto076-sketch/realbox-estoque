#!/usr/bin/env bash
# Backup do Real Box para Linux (equivalente ao backup.ps1).
# Agendar todo dia às 23h:  crontab -e  ->  0 23 * * * /caminho/do/projeto/scripts/backup.sh
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$RAIZ/.env"
[ -f "$ENV_FILE" ] || { echo "Arquivo .env não encontrado em $RAIZ" >&2; exit 1; }

ler() { grep -E "^$1=" "$ENV_FILE" | tail -n1 | cut -d= -f2- ; }

DB_NAME="$(ler DB_NAME)"; DB_USER="$(ler DB_USER)"
DB_HOST="$(ler DB_HOST)"; DB_PORT="$(ler DB_PORT)"
DESTINO="$(ler BACKUP_DIR)"; DESTINO="${DESTINO:-backups}"
[[ "$DESTINO" = /* ]] || DESTINO="$RAIZ/$DESTINO"
RETENCAO="$(ler BACKUP_RETENCAO_DIAS)"; RETENCAO="${RETENCAO:-30}"

mkdir -p "$DESTINO"
LOG="$DESTINO/backup.log"
ARQUIVO="$DESTINO/${DB_NAME}_$(date +%Y%m%d_%H%M%S).dump"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S')  $*" | tee -a "$LOG"; }

trap 'rm -f "$ARQUIVO"; log "FALHA no backup"; exit 1' ERR

log "Iniciando backup de '$DB_NAME'..."
PGPASSWORD="$(ler DB_PASSWORD)" pg_dump -h "${DB_HOST:-localhost}" -p "${DB_PORT:-5432}" -U "$DB_USER" \
    --format=custom --compress=9 --no-password --file="$ARQUIVO" "$DB_NAME"
pg_restore --list "$ARQUIVO" > /dev/null
log "OK: $(basename "$ARQUIVO") ($(du -h "$ARQUIVO" | cut -f1))"

find "$DESTINO" -name "${DB_NAME}_*.dump" -mtime +"$RETENCAO" -print -delete | while read -r f; do
    log "Removido (mais de $RETENCAO dias): $(basename "$f")"
done
