#!/usr/bin/env bash
set -euo pipefail
umask 077

REMOTE_HOST="${SOCIALEVAL_BACKUP_HOST:-social}"
REMOTE_ROOT="${SOCIALEVAL_REMOTE_BACKUP_ROOT:-/home/jinyh/socialeval-backups}"
LOCAL_ROOT="${SOCIALEVAL_LOCAL_BACKUP_ROOT:-/Users/bright/projects/SocialEval-backups/social}"
BACKUP_ID="${1:-}"

mkdir -p "${LOCAL_ROOT}/releases" "${LOCAL_ROOT}/staging"
chmod 700 "${LOCAL_ROOT}" "${LOCAL_ROOT}/releases" "${LOCAL_ROOT}/staging"

if [ -z "${BACKUP_ID}" ]; then
  BACKUP_ID="$(ssh "${REMOTE_HOST}" "cat '${REMOTE_ROOT}/LATEST'" | tr -d '[:space:]')"
fi
if [ -z "${BACKUP_ID}" ]; then
  echo "ERROR: Could not determine remote backup_id" >&2
  exit 1
fi

target_dir="${LOCAL_ROOT}/releases/${BACKUP_ID}"
if [ -d "${target_dir}" ] && [ -f "${target_dir}/manifest.json" ]; then
  echo "Snapshot ${BACKUP_ID} already present at ${target_dir}; re-verifying checksums..."
else
  stage_dir="${LOCAL_ROOT}/staging/pull-${BACKUP_ID}-$$"
  mkdir -p "${stage_dir}"
  trap 'rm -rf "${stage_dir}"' EXIT
  # Do NOT use --delete: remote retention/deletion must never propagate to Mac
  rsync -az --partial "${REMOTE_HOST}:${REMOTE_ROOT}/releases/${BACKUP_ID}/" "${stage_dir}/"
  mv "${stage_dir}" "${target_dir}"
fi

# Verify encrypted artifact SHA-256 and sizes against manifest.json
python3 - "${target_dir}" << 'PYEOF'
import hashlib, json, sys
from pathlib import Path

target = Path(sys.argv[1])
manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
for name, meta in manifest["artifacts"].items():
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

chmod 700 "${target_dir}"
chmod 600 "${target_dir}"/*

# Record last verified pull
python3 - "${LOCAL_ROOT}/last-verified-pull.json" "${BACKUP_ID}" "${target_dir}" << 'PYEOF'
import json, sys
from datetime import datetime, timezone
out, backup_id, target_dir = sys.argv[1:]
with open(out, "w", encoding="utf-8") as fh:
    json.dump({
        "backup_id": backup_id,
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "path": target_dir,
    }, fh, indent=2)
    fh.write("\n")
PYEOF
chmod 600 "${LOCAL_ROOT}/last-verified-pull.json"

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
