import subprocess
import sys
import time

# One command starts all three nodes:  python run.py
# Each entry: (name, my port, ports of the other two)
NODES = [("a", 7001, "7002,7003"),
         ("b", 7002, "7001,7003"),
         ("c", 7003, "7001,7002")]

print("[run] Starting 3 nodes, one separate process each", flush=True)
print(f"[run] Python interpreter used: {sys.executable}", flush=True)

procs = []
for name, port, peers in NODES:
    cmd = [sys.executable, "node.py", "--name", name, "--port", str(port), "--peers", peers]
    print(f"[run] launching node {name}: {' '.join(cmd[1:])}", flush=True)
    p = subprocess.Popen(cmd)
    print(f"[run]    node {name} started with process id (PID) {p.pid}", flush=True)
    procs.append(p)
    time.sleep(0.3)   # small gap so the startup output of each node is easier to read

print("[run] All 3 nodes running. Press Ctrl+C to stop them all.", flush=True)
print("[run] -----------------------------------------------------", flush=True)

try:
    for p in procs:
        p.wait()
except KeyboardInterrupt:
    print("\n[run] Ctrl+C received -> stopping all nodes", flush=True)
    for p in procs:
        p.terminate()
    print("[run] Done.", flush=True)
