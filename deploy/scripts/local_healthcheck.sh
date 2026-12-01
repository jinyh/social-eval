#!/usr/bin/env bash
set -euo pipefail
umask 077

DEPLOY_DIR="${SOCIALEVAL_DEPLOY_DIR:-/home/jinyh/SocialEval}"
ENV_FILE="${SOCIALEVAL_ENV_FILE:-${DEPLOY_DIR}/.env.production}"
BACKUP_ROOT="${SOCIALEVAL_BACKUP_ROOT:-/home/jinyh/socialeval-backups}"
MAX_BACKUP_AGE_SECONDS="${SOCIALEVAL_MAX_BACKUP_AGE_SECONDS:-72000}"
ALERT_THROTTLE_SECONDS="${SOCIALEVAL_ALERT_THROTTLE_SECONDS:-3600}"
CHECK_STALLED="${SOCIALEVAL_CHECK_STALLED:-false}"
IGNORED_RECOVERING_IDS="${SOCIALEVAL_IGNORED_RECOVERING_IDS:-}"
STATE_DIR="${BACKUP_ROOT}/health-state"
mkdir -p "${STATE_DIR}"

send_throttled_alert() {
  local key="$1"
  local detail="$2"
  local stamp="${STATE_DIR}/alert-${key}.ts"
  local now
  now="$(date +%s)"
  if [ -f "${stamp}" ]; then
    local last
    last="$(cat "${stamp}" 2>/dev/null || echo 0)"
    if [ $((now - last)) -lt "${ALERT_THROTTLE_SECONDS}" ]; then
      return 0
    fi
  fi
  echo "${now}" > "${stamp}"
  if [ -f "${DEPLOY_DIR}/deploy/scripts/send_operations_alert.py" ]; then
    /usr/bin/python3 "${DEPLOY_DIR}/deploy/scripts/send_operations_alert.py" \
      --env-file "${ENV_FILE}" \
      --unit "socialeval-healthcheck (${detail})" >/dev/null 2>&1 || true
  fi
}

fail_check() {
  local key="$1"
  local detail="$2"
  echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] HEALTH_FAIL [${key}]: ${detail}" >&2
  send_throttled_alert "${key}" "${detail}"
  exit 1
}

public_base_url="$(awk -F= '/^PUBLIC_BASE_URL=/{print substr($0, index($0, "=")+1); exit}' "${ENV_FILE}")"
if [ -z "${public_base_url}" ]; then
  fail_check "env" "missing_PUBLIC_BASE_URL"
fi

# 1. Public liveness
if ! curl --fail --silent --show-error --max-time 15 "${public_base_url%/}/api/health/live" >/dev/null; then
  fail_check "live" "public_health_live_failed"
fi

cd "${DEPLOY_DIR}"

# 2. Container-internal readiness (DB, Redis, Storage)
if ! docker compose --env-file "${ENV_FILE}" -f docker-compose.prod.yml exec -T api \
  python -c "import os, urllib.request; host=next((x.strip() for x in os.environ['ALLOWED_HOSTS'].split(',') if x.strip()), '127.0.0.1'); urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000/api/health/ready', headers={'Host': host}), timeout=10)" >/dev/null; then
  fail_check "ready" "internal_health_ready_failed"
fi

# 3. Disk usage (<85%)
disk_percent="$(df -P "${BACKUP_ROOT}" | awk 'NR==2 {gsub("%", "", $5); print $5}')"
if [ "${disk_percent}" -ge 85 ]; then
  fail_check "disk" "disk_usage_${disk_percent}pct"
fi

# 4. Backup freshness (<20h by default, ahead of 24h RPO)
backup_stamp="${BACKUP_ROOT}/last-successful-backup"
if [ ! -f "${backup_stamp}" ]; then
  fail_check "backup_missing" "no_successful_backup_marker"
fi
now="$(date +%s)"
modified="$(stat -c %Y "${backup_stamp}")"
age=$((now - modified))
if [ "${age}" -gt "${MAX_BACKUP_AGE_SECONDS}" ]; then
  fail_check "backup_stale" "backup_age_${age}s_exceeds_${MAX_BACKUP_AGE_SECONDS}s"
fi

# 5. Optional operational stall/recovering check (enabled after Phase 2 recovery)
if [ "${CHECK_STALLED}" = "true" ]; then
  stalled_out="$(docker compose --env-file "${ENV_FILE}" -f docker-compose.prod.yml exec -T \
    -e "SOCIALEVAL_IGNORED_RECOVERING_IDS=${IGNORED_RECOVERING_IDS}" api python -c "
import os
from datetime import timedelta
from sqlalchemy import text
from src.core.database import SessionLocal
from src.core.time import utc_now
db = SessionLocal()
try:
    cutoff = utc_now() - timedelta(minutes=45)
    stalled_wu = db.execute(text(\"SELECT count(*) FROM evaluation_work_units WHERE status='running' AND COALESCE(heartbeat_at, started_at, created_at) < :c\"), {'c': cutoff}).scalar() or 0
    stalled_sub = db.execute(text(\"SELECT count(*) FROM editorial_submissions WHERE status IN ('queued','anonymizing','prechecking','journal_fit_check','evaluating','generating_opinions') AND updated_at < :c\"), {'c': cutoff}).scalar() or 0
    ignored = [x.strip() for x in os.environ.get('SOCIALEVAL_IGNORED_RECOVERING_IDS', '').split(',') if x.strip()]
    rec_ids = [r[0] for r in db.execute(text(\"SELECT id FROM editorial_submissions WHERE status='recovering'\")).fetchall()]
    rec_sub = sum(1 for sid in rec_ids if sid not in ignored)
    print(f'{stalled_wu},{stalled_sub},{rec_sub}')
finally:
    db.close()
")"
  IFS=, read -r stalled_wu stalled_sub rec_sub <<< "${stalled_out}"
  if [ "${stalled_wu}" -gt 0 ] || [ "${stalled_sub}" -gt 0 ] || [ "${rec_sub}" -gt 0 ]; then
    fail_check "stalled" "stalled_wu=${stalled_wu}_stalled_sub=${stalled_sub}_recovering=${rec_sub}"
  fi
fi

echo "HEALTH_OK disk=${disk_percent}% backup_age=${age}s"
