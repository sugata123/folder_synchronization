import argparse
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scanner import scan_folder
from index import load_index, save_index, update_index, compare

SYNC_INTERVAL = 3   # seconds between rounds - change this to slow things down

# =====================================================================
# PART 1: Who am I?
# =====================================================================
parser = argparse.ArgumentParser()
parser.add_argument("--name", required=True)
parser.add_argument("--port", type=int, required=True)
parser.add_argument("--peers", required=True)
args = parser.parse_args()
ME = args.name

NODE_DIR = f"node-{ME}"
SHARED = os.path.join(NODE_DIR, "shared")
OFFLINE_FLAG = os.path.join(NODE_DIR, "OFFLINE")
INDEX_FILE = os.path.join(NODE_DIR, "index.json")      # bookkeeping: OUTSIDE shared/
PEERS = [f"http://127.0.0.1:{p}" for p in args.peers.split(",")]
os.makedirs(SHARED, exist_ok=True)

index = load_index(INDEX_FILE)
# Only the sync thread changes `index`. The server hands out this ready-made
# copy, so the two threads never touch the same dict at the same time.
published_index = json.dumps(index).encode()


def log(msg):
    print(f"[{ME}] {msg}", flush=True)


def is_offline():
    return os.path.exists(OFFLINE_FLAG)


log(f"started on port {args.port}, peers {PEERS}, {len(index)} entries in index")


# =====================================================================
# PART 2: SERVER - peers ask me for my index and my files
# =====================================================================
class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body=b""):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if is_offline():
            return self.reply(503)                         # accept nothing

        url = urllib.parse.urlparse(self.path)
        if url.path == "/ping":
            return self.reply(200, f"pong from {ME}".encode())

        if url.path == "/index":                           # "what files do you know?"
            return self.reply(200, published_index)

        if url.path == "/file":                            # "send me this file's bytes"
            rel = urllib.parse.parse_qs(url.query)["path"][0]
            try:
                with open(os.path.join(SHARED, rel), "rb") as f:
                    return self.reply(200, f.read())
            except FileNotFoundError:
                return self.reply(404)

        self.reply(404)

    def log_message(self, *a):
        pass


# =====================================================================
# PART 3: Helpers to talk to a peer and to change my folder
# =====================================================================
def fetch(url):
    with urllib.request.urlopen(url, timeout=2) as r:
        return r.read()


def fetch_index(peer):
    return json.loads(fetch(peer + "/index"))


def fetch_file(peer, rel):
    return fetch(peer + "/file?path=" + urllib.parse.quote(rel))


def write_file(rel, data):
    """Write to a temp file OUTSIDE shared/, then move it in one step,
    so the scanner never sees a half-written file."""
    target = os.path.join(SHARED, rel)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = os.path.join(NODE_DIR, "incoming.tmp")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, target)


def delete_file(rel):
    try:
        os.remove(os.path.join(SHARED, rel))
    except FileNotFoundError:
        pass


# =====================================================================
# PART 4: MERGE - compare one peer's index with mine, file by file
# =====================================================================
def conflict_name(rel, h):
    """report.txt + hash 1a2b3c4d...  ->  report.conflict-1a2b3c4d.txt"""
    base, ext = os.path.splitext(rel)
    return f"{base}.conflict-{h[:8]}{ext}"


def sort_key(v):
    """THE RULE. The version with the BIGGER key wins:
       1st: an edit beats a delete
       2nd: more edits in total (sum of the version vector)
       3rd: tie-break on the content hash (just a fixed, fair coin toss)"""
    return (not v["deleted"], sum(v["vv"].values()), v["hash"] or "")


def handle_conflict(peer, peer_name, rel, mine, theirs):
    # Both versions together have seen every edit -> merged vector
    merged = {n: max(mine["vv"].get(n, 0), theirs["vv"].get(n, 0))
              for n in set(mine["vv"]) | set(theirs["vv"])}

    # Case 1: different history but SAME content (or both deleted) -> no real conflict
    if mine["hash"] == theirs["hash"]:
        index[rel] = {**mine, "vv": merged}
        return

    # Case 2: real conflict -> every node picks the same winner with the same rule
    theirs_wins = sort_key(theirs) > sort_key(mine)
    winner, loser = (theirs, mine) if theirs_wins else (mine, theirs)
    log(f"   CONFLICT {rel}: mine {mine['vv']} vs {peer_name} {theirs['vv']} "
        f"-> winner is {'THEIRS' if theirs_wins else 'MINE'}")

    # Save the loser as a separate file, so nobody's work is lost
    if not loser["deleted"]:
        if loser is mine:
            with open(os.path.join(SHARED, rel), "rb") as f:
                data = f.read()
        else:
            data = fetch_file(peer, rel)
        copy = conflict_name(rel, loser["hash"])
        write_file(copy, data)
        log(f"   KEPT LOSER as {copy}")

    # Put the winner at the original name
    if theirs_wins:
        if theirs["deleted"]:
            delete_file(rel)
        else:
            write_file(rel, fetch_file(peer, rel))

    index[rel] = {**winner, "vv": merged}


def merge_from(peer, peer_name, their_index):
    for rel, theirs in their_index.items():
        mine = index.get(rel)
        result = "newer" if mine is None else compare(theirs["vv"], mine["vv"])

        if result in ("same", "older"):
            continue                                       # I already have it (or better)

        if result == "conflict":
            handle_conflict(peer, peer_name, rel, mine, theirs)
            continue

        # result == "newer": their version includes everything mine has, plus more
        if theirs["deleted"]:
            log(f"   DELETE  {rel}  (tombstone {theirs['vv']} from {peer_name})")
            delete_file(rel)
        else:
            log(f"   COPY    {rel}  (version {theirs['vv']} from {peer_name})")
            write_file(rel, fetch_file(peer, rel))
        index[rel] = theirs                                # remember: I now hold their version


# =====================================================================
# PART 5: The sync loop - scan my folder, then pull from each peer
# =====================================================================
def sync_loop():
    global published_index
    round_no = 0
    while True:
        time.sleep(SYNC_INTERVAL)
        round_no += 1

        # 5a. Notice MY OWN changes (works even while offline)
        for kind, rel in update_index(index, scan_folder(SHARED), ME):
            log(f"LOCAL  {kind:10} {rel}  -> vv {index[rel]['vv']}")

        # 5b. Talk to peers only when online
        if is_offline():
            log(f"round {round_no}: OFFLINE - only watching my own folder")
        else:
            for peer in PEERS:
                peer_name = "port " + peer.rsplit(":", 1)[1]
                try:
                    their_index = fetch_index(peer)
                except Exception:
                    continue                    # peer OFFLINE (503) or not running: try next round
                try:
                    merge_from(peer, peer_name, their_index)
                except Exception as e:
                    log(f"   problem syncing with {peer_name}: {e} - will retry next round")

        save_index(INDEX_FILE, index)
        published_index = json.dumps(index).encode()


threading.Thread(target=sync_loop, daemon=True).start()
ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
