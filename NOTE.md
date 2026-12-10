# Design note

## 1. When two nodes hold different contents for the same file, what decides the result?

Every file carries a **version vector**: one counter per node, e.g. `{a:2, b:1}`. A node adds 1 to *its own* counter whenever a person adds, edits or deletes that file in its folder. A deletion is kept as a **tombstone** (a record "deleted", with its own vector).

To compare version X with version Y, look at each node's counter:

- X is **≥ Y everywhere and > somewhere** → X is **newer**. Everyone takes X (copy the content, or delete if X is a tombstone).
- **All equal** → same version, nothing to do.
- X is **bigger in one place and smaller in another** → **conflict**: both were changed while apart. Then, in order, the version with the bigger value wins:
  1. an **edit beats a delete**;
  2. **more edits in total** (sum of the vector);
  3. tie → the **larger content hash** (SHA-256, compared as text) — a fixed coin toss every node tosses the same way.

  The losing version is **not discarded**: it is saved next to the winner as `name.conflict-<first 8 chars of its hash>.ext` and syncs like any other file. The winner gets the element-wise **maximum** of both vectors, so it is newer than either side and settles everywhere.

**Worked example.** `r.txt` is `{a:1}` everywhere. B goes offline. Alice edits on A → `{a:2}`. Bob edits on B → `{a:1, b:1}`. B returns. A is bigger on `a`, B is bigger on `b` → conflict. Not deleted on either side; sums are 2 and 2; so the larger hash wins. Say Bob's does: every node ends with Bob's text in `r.txt` at `{a:2, b:1}` and Alice's text in `r.conflict-xxxxxxxx.txt`.

If both sides have the same content (or both deleted it), it is not a conflict: the vectors are merged and nothing changes on disk.

## 2. Situations the system cannot resolve on its own

**Concurrent edits to the same file.** The system does not merge contents (text or binary). It picks a winner by the rule above and keeps the other version as a `.conflict-` file. That file appearing in the folder, plus a `CONFLICT` / `KEPT LOSER` log line, is how the person is told; they decide by hand what the file should contain and delete the copy. **Binary files** are treated exactly the same way: whole-file winner plus a conflict copy.

**Delete vs edit.** If one person deletes a file while another edits it, the edit wins and the file comes back. This is the one case where a delete does not stick, by design: the alternative would silently lose the edit.

## 3. Assumptions

- **Machines:** three nodes with fixed, unique names (`a`, `b`, `c`) and fixed addresses given at start-up. Each node's `index.json` stays with its folder. Processes are not killed; nodes only go offline via the marker file.
- **Clocks:** none. No decision uses timestamps, so clock differences don't matter.
- **Network:** when the `OFFLINE` file is absent, peers can reach each other over HTTP. A failed request is simply retried on the next round (every 3 s). Peers are trusted (no security).
- **People:** they use the folder normally, through files. A person is not editing a file at the exact moment an incoming version is being written to it (there is a window of up to one sync round between the scan and the write). Files fit in memory.
- **File system:** all nodes use the same kind of file system (no case-sensitivity mismatch, e.g. `A.txt` vs `a.txt`).

## 4. What I decided not to handle, and why

- **Content merging** (line-by-line for text). This is out of scope for the time budget; the conflict copy keeps both versions, which satisfies "nothing lost without telling".
- **Renames** are seen as delete + add. That is correct, just not efficient.
- **Empty folders** are not synced, and empty folders left after deletes are not removed. Only files carry data.
- **Tombstone clean-up.** Tombstones are kept forever. With three nodes and small folders the cost is tiny, and removing them safely needs every node to confirm it has seen them.
- **Edits during a sync write.** Writes go to a temp file and are moved in atomically, so nobody sees a half-written file, but there is no locking against a person saving at that same instant.
- **Crash safety, security, discovery, more than three nodes, speed, large files:** listed as not required by the assignment.
