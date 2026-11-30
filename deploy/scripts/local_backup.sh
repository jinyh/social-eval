#!/usr/bin/env bash
set -euo pipefail
umask 077

DEPLOY_DIR="${SOCIALEVAL_DEPLOY_DIR:-/home/jinyh/SocialEval}"
ENV_FILE="${SOCIALEVAL_ENV_FILE:-${DEPLOY_DIR}/.env.production}"
BACKUP_ROOT="${SOCIALEVAL_BACKUP_ROOT:-/home/jinyh/socialeval-backups}"
CERT_FILE="${SOCIALEVAL_BACKUP_CERT:-/home/jinyh/.config/socialeval/backup-cert.pem}"
POSTGRES_USER="${POSTGRES_USER:-socialeval}"
POSTGRES_DB="${POSTGRES_DB:-socialeval}"
LOG_FILE="${BACKUP_ROOT}/backup.log"

mkdir -p "${BACKUP_ROOT}/releases" "${BACKUP_ROOT}/staging"

alert_failure() {
  local reason="$1"
  echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] ERROR: ${reason}" >> "${LOG_FILE}"
  if [ -f "${DEPLOY_DIR}/deploy/scripts/send_operations_alert.py" ]; then
    /usr/bin/python3 "${DEPLOY_DIR}/deploy/scripts/send_operations_alert.py" \
      --env-file "${ENV_FILE}" \
      --unit "socialeval-local-backup (${reason})" >/dev/null 2>&1 || true
  fi
}

# Exclusive lock to prevent overlapping backups
exec 9>"${BACKUP_ROOT}/.backup.lock"
if ! flock -n 9; then
  echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] SKIP: another backup is already running" >> "${LOG_FILE}"
  exit 0
fi

# Verify cert & disk space
if [ ! -r "${CERT_FILE}" ]; then
  alert_failure "missing_backup_cert"
  exit 1
fi
disk_pct="$(df -P "${BACKUP_ROOT}" | awk 'NR==2 {gsub("%", "", $5); print $5}')"
avail_kb="$(df -Pk "${BACKUP_ROOT}" | awk 'NR==2 {print $4}')"
if [ "${disk_pct}" -ge 85 ] || [ "${avail_kb}" -lt 2097152 ]; then
  alert_failure "insufficient_disk_${disk_pct}pct"
  exit 1
fi

backup_id="$(date -u +%Y%m%dT%H%M%SZ)"
tmp_dir="${BACKUP_ROOT}/staging/work-${backup_id}-$$"
pub_tmp="${BACKUP_ROOT}/staging/pub-${backup_id}-$$"
mkdir -p "${tmp_dir}" "${pub_tmp}"
cleanup() {
  rm -rf "${tmp_dir}" "${pub_tmp}"
}
trap cleanup EXIT
trap 'alert_failure "backup_failed_${backup_id}"' ERR

cd "${DEPLOY_DIR}"

# 1. PostgreSQL logical dump + archive directory verification
pg_plain="${tmp_dir}/postgres-${backup_id}.dump"
docker compose --env-file "${ENV_FILE}" -f docker-compose.prod.yml exec -T postgres \
  pg_dump -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" -Fc > "${pg_plain}"
docker compose --env-file "${ENV_FILE}" -f docker-compose.prod.yml exec -T postgres \
  pg_restore --list < "${pg_plain}" >/dev/null

# 2. Application data (/app/data -> /srv/socialeval/app) archive + verification
app_plain="${tmp_dir}/app-data-${backup_id}.tar.gz"
docker compose --env-file "${ENV_FILE}" -f docker-compose.prod.yml exec -T api \
  tar -czf - -C /app data > "${app_plain}"
tar -tzf "${app_plain}" >/dev/null

# 3. Asymmetric public-key encryption (server holds public cert only)
pg_enc="${pub_tmp}/postgres-${backup_id}.dump.cms"
app_enc="${pub_tmp}/app-data-${backup_id}.tar.gz.cms"
openssl cms -encrypt -binary -aes-256-cbc -in "${pg_plain}" -out "${pg_enc}" "${CERT_FILE}"
openssl cms -encrypt -binary -aes-256-cbc -in "${app_plain}" -out "${app_enc}" "${CERT_FILE}"

# 4. Collect metadata & SHA-256 manifest
alembic_rev="$(docker compose --env-file "${ENV_FILE}" -f docker-compose.prod.yml exec -T api alembic current 2>/dev/null | grep -E '^[0-9a-f]+' | tail -n 1 || echo unknown)"
git_head="$(git rev-parse HEAD 2>/dev/null || echo unknown)"
compose_sha="$(sha256sum docker-compose.prod.yml | awk '{print $1}')"
caddy_sha="$(sha256sum deploy/Caddyfile | awk '{print $1}')"
pg_plain_sha="$(sha256sum "${pg_plain}" | awk '{print $1}')"
pg_plain_bytes="$(stat -c %s "${pg_plain}")"
pg_enc_sha="$(sha256sum "${pg_enc}" | awk '{print $1}')"
pg_enc_bytes="$(stat -c %s "${pg_enc}")"
app_plain_sha="$(sha256sum "${app_plain}" | awk '{print $1}')"
app_plain_bytes="$(stat -c %s "${app_plain}")"
app_enc_sha="$(sha256sum "${app_enc}" | awk '{print $1}')"
app_enc_bytes="$(stat -c %s "${app_enc}")"

# Wipe plaintext staging immediately before publishing
rm -rf "${tmp_dir}"

/usr/bin/python3 - "${pub_tmp}/manifest.json" "${backup_id}" "${alembic_rev}" "${git_head}" \
  "${compose_sha}" "${caddy_sha}" \
  "${pg_plain_sha}" "${pg_plain_bytes}" "${pg_enc_sha}" "${pg_enc_bytes}" \
  "${app_plain_sha}" "${app_plain_bytes}" "${app_enc_sha}" "${app_enc_bytes}" << 'PYEOF'
import json, sys
from datetime import datetime, timezone
(
    out, backup_id, alembic_rev, git_head, compose_sha, caddy_sha,
    pg_p_sha, pg_p_b, pg_e_sha, pg_e_b,
    app_p_sha, app_p_b, app_e_sha, app_e_b,
) = sys.argv[1:]
manifest = {
    "schema_version": 1,
    "backup_id": backup_id,
    "created_at_utc": datetime.now(timezone.utc).isoformat(),
    "deploy_dir": "/home/jinyh/SocialEval",
    "alembic_revision": alembic_rev,
    "git_head": git_head,
    "encryption": "openssl-cms-aes-256-cbc-rsa4096",
    "config_sha256": {
        "docker-compose.prod.yml": compose_sha,
        "deploy/Caddyfile": caddy_sha,
    },
    "artifacts": {
        f"postgres-{backup_id}.dump.cms": {
            "kind": "postgres_custom_dump",
            "encrypted_sha256": pg_e_sha,
            "encrypted_bytes": int(pg_e_b),
            "plaintext_sha256": pg_p_sha,
            "plaintext_bytes": int(pg_p_b),
        },
        f"app-data-{backup_id}.tar.gz.cms": {
            "kind": "app_data_tar_gz",
            "encrypted_sha256": app_e_sha,
            "encrypted_bytes": int(app_e_b),
            "plaintext_sha256": app_p_sha,
            "plaintext_bytes": int(app_p_b),
        },
    },
}
with open(out, "w", encoding="utf-8") as fh:
    json.dump(manifest, fh, indent=2, ensure_ascii=False)
    fh.write("\n")
PYEOF

# 5. Atomic publish of release directory & freshness markers
release_dir="${BACKUP_ROOT}/releases/${backup_id}"
mv "${pub_tmp}" "${release_dir}"
printf '%s\n' "${backup_id}" > "${BACKUP_ROOT}/.LATEST.tmp"
mv "${BACKUP_ROOT}/.LATEST.tmp" "${BACKUP_ROOT}/LATEST"
date -u +%Y-%m-%dT%H:%M:%SZ > "${BACKUP_ROOT}/.last-successful-backup.tmp"
mv "${BACKUP_ROOT}/.last-successful-backup.tmp" "${BACKUP_ROOT}/last-successful-backup"

# 6. Retention rotation: keep latest 7 daily + 4 weekly snapshots (never remove current backup_id)
/usr/bin/python3 - "${BACKUP_ROOT}/releases" "${backup_id}" << 'PYEOF'
import shutil, sys
from datetime import datetime
from pathlib import Path

releases = Path(sys.argv[1])
current_id = sys.argv[2]
entries = []
for child in sorted(releases.iterdir(), reverse=True):
    if not child.is_dir():
        continue
    try:
        dt = datetime.strptime(child.name, "%Y%m%dT%H%M%SZ")
    except ValueError:
        continue
    entries.append((child, dt))

keep = {current_id}
days_kept, weeks_kept = set(), set()
for child, dt in entries:
    day_key = dt.strftime("%Y-%m-%d")
    week_key = dt.strftime("%G-W%V")
    if len(days_kept) < 7 and day_key not in days_kept:
        days_kept.add(day_key)
        keep.add(child.name)
    elif len(weeks_kept) < 4 and week_key not in weeks_kept:
        weeks_kept.add(week_key)
        keep.add(child.name)

for child, _ in entries:
    if child.name not in keep:
        shutil.rmtree(child)
PYEOF

echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] OK: backup_id=${backup_id} pg_enc=${pg_enc_bytes}B app_enc=${app_enc_bytes}B" >> "${LOG_FILE}"
echo "BACKUP_OK ${backup_id}"
