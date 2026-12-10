# p2p-sync — folder sync without a server

Three nodes keep three folders (`node-a/shared`, `node-b/shared`, `node-c/shared`) identical.
There is no server and no cloud: each node talks directly to the other two over HTTP on `localhost`.
People can add, edit and delete files while a node is offline; when it comes back, everything catches up.

- **Answers to the four questions:** [NOTE.md](NOTE.md)
- **Step-by-step walkthrough with every command:** [docs/TUTORIAL.md](docs/TUTORIAL.md)

---

## Quick start

Requires **Python 3.8+**. Standard library only — nothing to install.

```bash
git clone <this-repo-url>
cd p2p-sync
python run.py
```

This one command starts all three nodes:

| Node | Port | Folder | Offline marker |
|------|------|--------|----------------|
| A | 7001 | `node-a/shared/` | `node-a/OFFLINE` |
| B | 7002 | `node-b/shared/` | `node-b/OFFLINE` |
| C | 7003 | `node-c/shared/` | `node-c/OFFLINE` |

The folders are created on first start. Press **Ctrl+C** to stop all three.

## Taking a node offline

Exactly as the assignment specifies — a marker file next to (not inside) the shared folder:

```bash
touch node-b/OFFLINE     # B sends nothing and accepts nothing (HTTP 503)
rm node-b/OFFLINE        # B is back on the network and catches up
```

While offline, a node keeps running and keeps recording its own local changes, so they are sent out when it reconnects.

## Checking that the folders match

Run from the repo root. Prints `ALL THREE FOLDERS ARE IDENTICAL` when sync has settled (allow ~10 seconds after the last change):

```bash
diff -r node-a/shared node-b/shared && diff -r node-a/shared node-c/shared && echo "ALL THREE FOLDERS ARE IDENTICAL"
```

---

## How it works (short version)

```
           every 3 seconds, on every node
   ┌──────────────────────────────────────────────┐
   │ 1. SCAN    my shared/ folder (content hashes) │
   │ 2. RECORD  local changes in my index          │──►  node-x/index.json
   │ 3. PULL    each peer's index  (GET /index)    │
   │ 4. MERGE   file by file, using version vectors│
   │            newer  → copy it  (GET /file)       │
   │            tombstone newer → delete mine      │
   │            conflict → fixed rule + keep loser │
   └──────────────────────────────────────────────┘
```

- **Content hashes** (SHA-256) detect changes — not timestamps, so clocks don't matter.
- **Version vectors** (`{"a": 2, "b": 1}`) record which edits each version contains, so a node can tell *newer*, *older* and *concurrent* apart.
- **Tombstones** remember deletions, so a deleted file is not resurrected by a node that was offline.
- **Pull only:** every node only fetches from peers and only changes its own folder. An offline node catches up in both directions without any special code.
- **Conflicts** (two nodes changed the same file while apart): every node picks the same winner with the same rule, and the losing version is kept as `name.conflict-<hash>.ext`. Nothing is lost silently.

The exact rule is in [NOTE.md](NOTE.md).

## Files

| File | What it does |
|------|--------------|
| `run.py` | Starts the three nodes (one process each) |
| `node.py` | One node: HTTP server (`/ping`, `/index`, `/file`), sync loop, merge and conflict rule |
| `index.py` | The node's memory: version vectors, tombstones, `compare()` |
| `scanner.py` | Scans a folder and fingerprints every file by content |

Bookkeeping lives **outside** the shared folder (`node-x/index.json`, `node-x/incoming.tmp`), so `node-a/shared` only ever holds normal user files.

## What the log lines mean

| Log line | Meaning |
|----------|---------|
| `LOCAL ADDED / CHANGED / DELETED x` | This node noticed a person's change in its own folder |
| `COPY x (version {...} from port 7002)` | Took a newer version from a peer |
| `DELETE x (tombstone {...} from ...)` | A peer's deletion is newer, so the local copy was removed |
| `CONFLICT x ... -> winner is THEIRS/MINE` | Concurrent edits; the fixed rule picked a winner |
| `KEPT LOSER as x.conflict-1a2b3c4d.txt` | The losing version was saved, so nobody's change is lost |

## Scenarios tested

All of these end with the three folders identical:

- add, edit and delete on any node; files in sub-folders
- one node offline: it adds files, others delete files, then it reconnects (both directions)
- one node left offline while the other two keep working
- the same file edited on two nodes while apart (edit vs edit)
- a file deleted on one node and edited on another while apart (edit vs delete)
- the same file edited on all three nodes while apart (three-way)

See [docs/TUTORIAL.md](docs/TUTORIAL.md) to reproduce each one.
