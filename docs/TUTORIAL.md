# Tutorial — try every scenario yourself

This walkthrough reproduces every requirement of the assignment with copy-paste commands. Each step says what to run, what you should see in the log, and which requirement it shows.

[← Back to README](../README.md) · [Design note](../NOTE.md)

---

## 0. Setup

You need **two terminals**, both in the repo folder.

**Terminal 1 — the nodes** (leave it running and watch it):

```bash
rm -rf node-a node-b node-c       # optional: start from a clean state
python run.py
```

**Terminal 2 — the "people"** using the folders. Run every command below here.

Two commands you will use after each step:

**CHECK** — show every file and its content on all three nodes:

```bash
for n in a b c; do echo "--- node-$n"; find node-$n/shared -type f | sort | while read f; do echo "$f: $(cat "$f")"; done; done
```

**SAME?** — confirm the three folders are identical:

```bash
diff -r node-a/shared node-b/shared && diff -r node-a/shared node-c/shared && echo "ALL THREE FOLDERS ARE IDENTICAL"
```

> Nodes sync every **3 seconds**. After each command, wait **about 6–10 seconds** before running CHECK.

---

## 1. A new file spreads to the others  *(Requirement 1)*

```bash
echo "one" > node-a/shared/x.txt
```

Log:

```
[a] LOCAL  ADDED      x.txt  -> vv {'a': 1}
[b]    COPY    x.txt  (version {'a': 1} from port 7001)
[c]    COPY    x.txt  (version {'a': 1} from port 7001)
```

A noticed the change and gave it version `{a:1}`. B and C pulled it.

## 2. An edit spreads  *(Requirement 1)*

```bash
echo "two" > node-b/shared/x.txt
```

Log: `[b] LOCAL CHANGED x.txt -> vv {'a': 1, 'b': 1}`, then `COPY` on A and C. CHECK shows `two` everywhere.

The vector now says "this version contains A's first edit and B's first edit".

## 3. Files in sub-folders

```bash
mkdir -p node-c/shared/docs
echo "plan" > node-c/shared/docs/plan.txt
```

Paths are relative to `shared/`, so `docs/plan.txt` means the same thing on every node. You may see B copy it *from A* rather than from C: a version is a version, whoever passes it on.

## 4. A deleted file stays deleted  *(Requirement 4)*

```bash
rm node-c/shared/x.txt
```

Log:

```
[c] LOCAL  DELETED    x.txt  -> vv {'a': 1, 'b': 1, 'c': 1}
[a]    DELETE  x.txt  (tombstone {'a': 1, 'b': 1, 'c': 1} from port 7003)
[b]    DELETE  x.txt  (tombstone {'a': 1, 'b': 1, 'c': 1} from ...)
```

C keeps a **tombstone**, a record that the file was deleted. Look at it:

```bash
cat node-c/index.json
```

You will see `"x.txt": {"deleted": true, "hash": null, "vv": {...}}`.

## 5. Offline node catches up in both directions  *(Requirement 2)*

Take B offline, then change things on both sides:

```bash
touch node-b/OFFLINE
echo "made while offline" > node-b/shared/fromb.txt    # B adds
rm node-a/shared/docs/plan.txt                         # A deletes
```

Log: B prints `round N: OFFLINE - only watching my own folder`. It still records `LOCAL ADDED fromb.txt`, but sends nothing. Others' requests to B get HTTP 503. CHECK shows the folders differ.

Bring B back:

```bash
rm node-b/OFFLINE
```

Log:

```
[a]    COPY    fromb.txt  (version {'b': 1} from port 7002)       ← B's work goes out
[c]    COPY    fromb.txt  ...
[b]    DELETE  docs/plan.txt  (tombstone {...} from port 7001)    ← others' work comes in
```

Run SAME? → `ALL THREE FOLDERS ARE IDENTICAL`.

Without the tombstone, B's old `plan.txt` would look like a new file and come back to life.

## 6. One node left offline  *(Requirement 6)*

```bash
touch node-c/OFFLINE
echo "only a and b" > node-a/shared/ab.txt
echo "more"         > node-b/shared/more.txt
```

A and B keep syncing with each other; C is skipped without errors. Later:

```bash
rm node-c/OFFLINE
```

C catches up. Run SAME?.

## 7. Conflict: the same file edited on two nodes while apart  *(Requirement 3)*

```bash
echo "base" > node-a/shared/r.txt
```

Wait until it has spread, then:

```bash
touch node-b/OFFLINE
echo "Alice version" > node-a/shared/r.txt
echo "Bob version"   > node-b/shared/r.txt
```

Wait ~6 seconds, so both nodes record their own edit, then:

```bash
rm node-b/OFFLINE
```

Log:

```
[a]    CONFLICT r.txt: mine {'a': 2} vs port 7002 {'a': 1, 'b': 1} -> winner is THEIRS
[a]    KEPT LOSER as r.conflict-dc3c6ea0.txt
```

(Which side wins depends on the content hash, so yours may say MINE.)

CHECK on all three nodes:

```
r.txt                      ← the winner
r.conflict-xxxxxxxx.txt    ← the other version, kept so nothing is lost
```

Run SAME? → identical. The rule is explained in [NOTE.md](../NOTE.md#1-when-two-nodes-hold-different-contents-for-the-same-file-what-decides-the-result).

## 8. Conflict: deleted on one node, edited on another

```bash
touch node-c/OFFLINE
rm node-a/shared/r.txt                       # A deletes
echo "Carol edit" > node-c/shared/r.txt      # C edits while offline
```

Wait ~6 seconds, then:

```bash
rm node-c/OFFLINE
```

Result on all three: `r.txt` contains `Carol edit`. **An edit beats a delete**, because otherwise Carol's work would be lost silently.

## 9. Three-way conflict

```bash
touch node-a/OFFLINE node-b/OFFLINE
echo "x1" > node-a/shared/t.txt
echo "x2" > node-b/shared/t.txt
echo "x3" > node-c/shared/t.txt
```

Wait ~6 seconds, then:

```bash
rm node-a/OFFLINE node-b/OFFLINE
```

After ~15 seconds every node has `t.txt` (the winner) and two `t.conflict-*.txt` files. Run SAME? → identical.

## 10. Final check  *(Requirement 5)*

Once all three nodes are online and nobody is editing:

```bash
diff -r node-a/shared node-b/shared && diff -r node-a/shared node-c/shared && echo "ALL THREE FOLDERS ARE IDENTICAL"
```

---

## Extra: talk to a node by hand

Each node is a small HTTP server. You can call it like a peer does:

```bash
curl http://127.0.0.1:7001/ping                      # pong from a
curl http://127.0.0.1:7001/index                     # A's whole index (JSON)
curl "http://127.0.0.1:7001/file?path=r.txt"         # content of r.txt on A
touch node-a/OFFLINE; curl -i http://127.0.0.1:7001/ping   # HTTP 503 while offline
rm node-a/OFFLINE
```

## Clean up

Ctrl+C in Terminal 1, then:

```bash
rm -rf node-a node-b node-c
```
