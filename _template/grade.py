#!/usr/bin/env python3
"""Grade the <NN-name> lab.

Run on the netlab host, where the lab containers resolve as clab-ml-<id>-<node>:

    python3 grade.py --id <n>            # all tasks
    python3 grade.py --id <n> --task 2   # selected tasks
    python3 grade.py --id <n> -v         # show the output behind failed checks

The script only runs operational commands (show, ping). It needs sshpass.
Values that change between runs (MACs, labels, ESIs) are read from both ends and compared, never
matched against fixed values. <List what isn't graded.>
"""
import argparse
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

PES = {"vr1": "172.16.0.1", "vr8": "172.16.0.8"}
CE_LOOPBACK = {"vce1-1": "10.1.255.1", "vce1-2": "10.1.255.2"}
TASKS = [1, 2]


class Lab:
    def __init__(self, lab_id, user, password, verbose):
        self.lab_id, self.user, self.password, self.verbose = lab_id, user, password, verbose
        self.cache = {}
        self.lock = threading.Lock()

    def run(self, node, cmd, cache=True):
        key = (node, cmd)
        if cache and key in self.cache:
            return self.cache[key]
        ssh = ["sshpass", "-p", self.password, "ssh", "-o", "StrictHostKeyChecking=no",
               "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=20",
               f"{self.user}@clab-ml-{self.lab_id}-{node}", cmd]
        try:
            out = subprocess.run(ssh, capture_output=True, text=True, timeout=120).stdout
        except subprocess.TimeoutExpired:
            out = ""
        with self.lock:
            self.cache[key] = out
        return out

    def prefetch(self, pairs):
        with ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(lambda p: self.run(*p), pairs))

    def ping(self, node, dest, source=None, count=3):
        cmd = f"ping {dest} count {count} rapid" + (f" source {source}" if source else "")
        for _ in range(2):  # retry once: the first packet can be lost to ARP
            out = self.run(node, cmd, cache=False)
            m = re.search(r"(\d+) packets transmitted, (\d+) packets received", out)
            ok = bool(m) and m.group(2) != "0" and m.group(1) == m.group(2) and "DUP!" not in out
            if ok or "DUP!" in out:
                break
        return ok, out


def active(cfg, pattern):
    """True if a `set` line matches pattern and no `deactivate` line covers it."""
    deact = [l[len("deactivate "):] for l in cfg.splitlines() if l.startswith("deactivate ")]
    for line in cfg.splitlines():
        if line.startswith("set ") and re.search(pattern, line):
            path = line[len("set "):]
            if not any(path == d or path.startswith(d + " ") for d in deact):
                return True
    return False


class Grader:
    def __init__(self, lab):
        self.lab = lab
        self.results = {}

    def check(self, task, ok, text, evidence=""):
        self.results.setdefault(task, []).append(bool(ok))
        print(f"  [{'PASS' if ok else 'FAIL'}] {text}")
        if not ok and self.lab.verbose and evidence:
            for line in evidence.strip().splitlines()[:15]:
                print(f"         | {line}")

    def config(self, node, path):
        return self.lab.run(node, f"show configuration {path} | display set")

    # ---- Task 1 ---------------------------------------------------------------------------
    def task1(self):
        print("\nTask 1: MPLS underlay")
        self.lab.prefetch([(n, "show route table inet.3 protocol ldp terse") for n in PES])
        for node in PES:
            out = self.lab.run(node, "show route table inet.3 protocol ldp terse")
            want = [lo for n, lo in PES.items() if n != node]
            missing = [lo for lo in want if f"{lo}/32" not in out]
            self.check(1, not missing, f"{node}: LDP /32 to {', '.join(want)}"
                       + (f" (missing {', '.join(missing)})" if missing else ""), out)

    # ---- Task 2 ---------------------------------------------------------------------------
    def task2(self):
        print("\nTask 2: <topic>")
        # Configuration check: a statement counts only if no deactivate line covers it.
        for node in PES:
            cfg = self.config(node, "interfaces ge-0/0/5")
            self.check(2, active(cfg, r"^set interfaces ge-0/0/5 flexible-vlan-tagging$"),
                       f"{node}: ge-0/0/5 flexible-vlan-tagging", cfg)
        # End-to-end check: loopback to loopback, sourced from the own loopback.
        for ce, lo in CE_LOOPBACK.items():
            for peer, plo in CE_LOOPBACK.items():
                if peer != ce:
                    ok, out = self.lab.ping(ce, plo, source=lo)
                    self.check(2, ok, f"{ce}: ping {peer} loopback {plo} source {lo}", out)

    def summary(self):
        print("\nSummary")
        total_ok = total = 0
        for task in sorted(self.results):
            res = self.results[task]
            ok = sum(res)
            total_ok += ok
            total += len(res)
            print(f"  Task {task}: {ok}/{len(res)} {'PASS' if ok == len(res) else 'FAIL'}")
        passed = sum(1 for r in self.results.values() if all(r))
        print(f"  Checks: {total_ok}/{total}   Tasks passed: {passed}/{len(self.results)}")
        return total_ok == total


def main():
    ap = argparse.ArgumentParser(description="Grade the <NN-name> lab")
    ap.add_argument("--id", required=True, help="netlab multilab ID (containers are clab-ml-<id>-<node>)")
    ap.add_argument("--task", type=int, nargs="*", choices=TASKS, help="tasks to grade (default: all)")
    ap.add_argument("--user", default="admin")
    ap.add_argument("--password", default="admin@123")
    ap.add_argument("-v", "--verbose", action="store_true", help="show device output for failed checks")
    args = ap.parse_args()

    grader = Grader(Lab(args.id, args.user, args.password, args.verbose))
    for task in args.task or TASKS:
        getattr(grader, f"task{task}")()
    sys.exit(0 if grader.summary() else 1)


if __name__ == "__main__":
    main()
