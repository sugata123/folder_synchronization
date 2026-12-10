import json
import os
import sys
import time

from scanner import scan_folder

# =====================================================================
# The INDEX is a node's memory. One entry per file it has EVER seen:
#
#   "hello.txt": {"hash": "98ea6e4f216f", "deleted": False, "vv": {"a": 2, "b": 1}}
#
#   hash    = fingerprint of the content (None if deleted)
#   deleted = True means "this file was deleted"  -> a TOMBSTONE
#   vv      = VERSION VECTOR: how many edits from each node this version includes
# =====================================================================


# ---------- PART 1: Load / save the index (outside shared/) ----------
def load_index(path):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {}


def save_index(path, index):
    with open(path, "w") as f:
        json.dump(index, f, indent=2, sort_keys=True)


# ---------- PART 2: Update the index from a fresh scan ----------
def update_index(index, snapshot, me):
    """Compare what is on disk (snapshot) with what I remember (index).
    Every local change bumps MY counter in that file's version vector."""
    changes = []

    # 2a. Files on disk: new, edited, or re-created after delete
    for path, h in snapshot.items():
        entry = index.get(path)
        if entry is None:
            kind = "ADDED"
        elif entry["deleted"]:
            kind = "RE-CREATED"
        elif entry["hash"] != h:
            kind = "CHANGED"
        else:
            continue                              # same content, nothing to do
        vv = dict(entry["vv"]) if entry else {}
        vv[me] = vv.get(me, 0) + 1                # bump MY counter
        index[path] = {"hash": h, "deleted": False, "vv": vv}
        changes.append((kind, path))

    # 2b. Files I remember but are gone from disk -> write a TOMBSTONE
    for path, entry in index.items():
        if not entry["deleted"] and path not in snapshot:
            vv = dict(entry["vv"])
            vv[me] = vv.get(me, 0) + 1
            index[path] = {"hash": None, "deleted": True, "vv": vv}
            changes.append(("DELETED", path))

    return changes


# ---------- PART 3: Compare two version vectors ----------
def compare(vv1, vv2):
    """Return 'same', 'newer' (vv1 has seen everything vv2 has, plus more),
    'older', or 'conflict' (each has an edit the other never saw)."""
    nodes = set(vv1) | set(vv2)
    ahead = any(vv1.get(n, 0) > vv2.get(n, 0) for n in nodes)
    behind = any(vv1.get(n, 0) < vv2.get(n, 0) for n in nodes)
    if ahead and behind:
        return "conflict"
    if ahead:
        return "newer"
    if behind:
        return "older"
    return "same"


# ---------- PART 4: Demo ----------
#   python index.py a      -> watches node-a/shared, keeps node-a/index.json
if __name__ == "__main__":
    me = sys.argv[1]
    shared = f"node-{me}/shared"
    index_file = f"node-{me}/index.json"       # NOT inside shared/
    os.makedirs(shared, exist_ok=True)

    index = load_index(index_file)
    print(f"[index-{me}] loaded {len(index)} entries from {index_file}")

    while True:
        changes = update_index(index, scan_folder(shared), me)
        for kind, path in changes:
            print(f"[index-{me}] {kind:10} {path:15} -> {index[path]}")
        if changes:
            save_index(index_file, index)
            print(f"[index-{me}] saved {index_file}")
        time.sleep(3)
