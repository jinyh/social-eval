#!/usr/bin/env bash
set -euo pipefail
umask 077

REMOTE_HOST="${SOCIALEVAL_BACKUP_HOST:-social}"
REMOTE_ROOT="${SOCIALEVAL_REMOTE_BACKUP_ROOT:-/home/jinyh/socialeval-backups}"
LOCAL_ROOT="${SOCIALEVAL_LOCAL_BACKUP_ROOT:-/Users/bright/projects/SocialEval-backups/social}"
QUIET_OFFLINE="${SOCIALEVAL_QUIET_OFFLINE:-false}"
WARN_AGE_HOURS="${SOCIALEVAL_PULL_WARN_HOURS:-20}"
ALERT_AGE_HOURS="${SOCIALEVAL_PULL_ALERT_HOURS:-24}"
BACKUP_ID=""

while [ $# -gt 0 ]; do
  case "$1" in
    --quiet-if-offline)
      QUIET_OFFLINE="true"
      shift
      ;;
    *)
      BACKUP_ID="$1"
      shift
      ;;
  esac
done

mkdir -p "${LOCAL_ROOT}/releases" "${LOCAL_ROOT}/staging"
chmod 700 "${LOCAL_ROOT}" "${LOCAL_ROOT}/releases" "${LOCAL_ROOT}/staging"

check_local_staleness() {
  python3 - "${LOCAL_ROOT}/last-verified-pull.json" "${WARN_AGE_HOURS}" "${ALERT_AGE_HOURS}" << 'PYEOF'
import json, sys
from datetime import datetime, timezone
from pathlib import Path

marker = Path(sys.argv[1])
warn_h = float(sys.argv[2])
alert_h = float(sys.argv[3])
if not marker.is_file():
    print("ALERT_STALE no_verified_local_backup")
    raise SystemExit(0)
data = json.loads(marker.read_text(encoding="utf-8"))
ts_raw = data.get("backup_created_at_utc")
if ts_raw:
    backup_dt = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
else:
    backup_dt = datetime.strptime(data["backup_id"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
age_h = (datetime.now(timezone.utc) - backup_dt).total_seconds() / 3600.0
if age_h >= alert_h:
    print(f"ALERT_STALE backup_id={data['backup_id']} age_hours={age_h:.2f}")
elif age_h >= warn_h:
    print(f"WARN_STALE backup_id={data['backup_id']} age_hours={age_h:.2f}")
else:
    print(f"LOCAL_FRESH backup_id={data['backup_id']} age_hours={age_h:.2f}")
PYEOF
}

SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=15)

if [ -z "${BACKUP_ID}" ]; then
  if ! BACKUP_ID="$(ssh "${SSH_OPTS[@]}" "${REMOTE_HOST}" "cat '${REMOTE_ROOT}/LATEST'" 2>/dev/null | tr -d '[:space:]')"; then
    if [ "${QUIET_OFFLINE}" = "true" ]; then
      echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] OFFLINE_SKIP host=${REMOTE_HOST}"
      check_local_staleness
      exit 0
    fi
    echo "ERROR: Could not reach ${REMOTE_HOST} to determine remote backup_id" >&2
    exit 1
  fi
fi
if [ -z "${BACKUP_ID}" ]; then
  echo "ERROR: Empty remote backup_id" >&2
  exit 1
fi

verify_snapshot_dir() {
  local dir="$1"
  python3 - "${dir}" << 'PYEOF'
import hashlib, json, sys
from pathlib import Path

target = Path(sys.argv[1])
manifest_path = target / "manifest.json"
if not manifest_path.is_file():
    raise SystemExit(f"MISSING manifest.json in {target}")
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
artifacts = manifest.get("artifacts")
if not isinstance(artifacts, dict) or not artifacts:
    raise SystemExit("INVALID manifest.json: empty artifacts")
for name, meta in artifacts.items():
    path = target / name
    if not path.is_file():
        raise SystemExit(f"MISSING artifact: {name}")
    actual_bytes = path.stat().st_size
    if actual_bytes != meta["encrypted_bytes"]:
        raise SystemExit(f"SIZE mismatch for {name}: {actual_bytes} != {meta['encrypted_bytes']}")
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    actual_sha = h.hexdigest()
    if actual_sha != meta["encrypted_sha256"]:
        raise SystemExit(f"SHA256 mismatch for {name}: {actual_sha} != {meta['encrypted_sha256']}")
    print(f"VERIFIED {name} ({actual_bytes} bytes, sha256={actual_sha[:16]}...)")
PYEOF
}

target_dir="${LOCAL_ROOT}/releases/${BACKUP_ID}"
if [ -d "${target_dir}" ] && [ -f "${target_dir}/manifest.json" ]; then
  echo "Snapshot ${BACKUP_ID} already present at ${target_dir}; re-verifying checksums..."
  verify_snapshot_dir "${target_dir}"
else
  stage_dir="${LOCAL_ROOT}/staging/pull-${BACKUP_ID}-$$"
  mkdir -p "${stage_dir}"
  trap 'rm -rf "${stage_dir}"' EXIT
  # Do NOT use --delete: remote retention/deletion must never propagate to Mac
  if ! rsync -az --partial -e "ssh -o BatchMode=yes -o ConnectTimeout=10" \
      "${REMOTE_HOST}:${REMOTE_ROOT}/releases/${BACKUP_ID}/" "${stage_dir}/"; then
    if [ "${QUIET_OFFLINE}" = "true" ]; then
      echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] OFFLINE_SKIP rsync_interrupted backup_id=${BACKUP_ID}"
      check_local_staleness
      exit 0
    fi
    exit 1
  fi
  # Verify manifest and encrypted artifact checksums in staging BEFORE publishing
  verify_snapshot_dir "${stage_dir}"
  chmod 700 "${stage_dir}"
  chmod 600 "${stage_dir}"/*
  mv "${stage_dir}" "${target_dir}"
fi

chmod 700 "${target_dir}"
chmod 600 "${target_dir}"/*

# Record last verified pull atomically (including backup creation timestamp from manifest)
marker_tmp="${LOCAL_ROOT}/.last-verified-pull.json.$$"
python3 - "${marker_tmp}" "${BACKUP_ID}" "${target_dir}" << 'PYEOF'
import json, sys
from datetime import datetime, timezone
from pathlib import Path

out, backup_id, target_dir = sys.argv[1:]
manifest = json.loads((Path(target_dir) / "manifest.json").read_text(encoding="utf-8"))
with open(out, "w", encoding="utf-8") as fh:
    json.dump({
        "backup_id": backup_id,
        "backup_created_at_utc": manifest.get("created_at_utc"),
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "path": target_dir,
    }, fh, indent=2)
    fh.write("\n")
PYEOF
chmod 600 "${marker_tmp}"
mv "${marker_tmp}" "${LOCAL_ROOT}/last-verified-pull.json"

# Local retention: keep 7 daily + 4 weekly (never remove current backup_id)
python3 - "${LOCAL_ROOT}/releases" "${BACKUP_ID}" << 'PYEOF'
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

echo "PULL_OK ${BACKUP_ID} -> ${target_dir}"
check_local_staleness
