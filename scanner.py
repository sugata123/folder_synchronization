import hashlib
import os
import sys
import time

# Files we never sync (Mac Finder creates .DS_Store by itself)
IGNORE = {".DS_Store"}


# =====================================================================
# PART 1: Fingerprint of one file
# =====================================================================
def file_hash(path):
    """Return a short fingerprint of the file's CONTENT.
    Same content -> same hash. One letter different -> totally different hash."""
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]   # first 12 chars are enough to read


# =====================================================================
# PART 2: Snapshot of a whole folder
# =====================================================================
def scan_folder(folder):
    """Walk the folder (and sub-folders) and return {relative_path: hash}."""
    snapshot = {}
    for root, dirs, files in os.walk(folder):
        for name in files:
            if name in IGNORE:
                continue
            full = os.path.join(root, name)
            rel = os.path.relpath(full, folder).replace(os.sep, "/")  # e.g. "docs/a.txt"
            snapshot[rel] = file_hash(full)
    return snapshot


# =====================================================================
# PART 3: Compare two snapshots -> what changed?
# =====================================================================
def diff(old, new):
    added = [p for p in new if p not in old]
    deleted = [p for p in old if p not in new]
    changed = [p for p in new if p in old and new[p] != old[p]]
    return added, changed, deleted


# =====================================================================
# PART 4: Demo - watch one folder and print what happens
#   Run:  python scanner.py node-a/shared
# =====================================================================
if __name__ == "__main__":
    folder = sys.argv[1]
    print(f"[scanner] watching {folder} every 3 seconds (Ctrl+C to stop)")

    old = scan_folder(folder)
    print(f"[scanner] first snapshot: {old}")

    scan_no = 0
    while True:
        time.sleep(3)
        scan_no += 1
        new = scan_folder(folder)
        added, changed, deleted = diff(old, new)

        if not (added or changed or deleted):
            print(f"[scanner] scan {scan_no}: no change ({len(new)} files)")
        for p in added:
            print(f"[scanner] scan {scan_no}: ADDED   {p}  hash={new[p]}")
        for p in changed:
            print(f"[scanner] scan {scan_no}: CHANGED {p}  hash {old[p]} -> {new[p]}")
        for p in deleted:
            print(f"[scanner] scan {scan_no}: DELETED {p}  (last hash was {old[p]})")

        old = new
