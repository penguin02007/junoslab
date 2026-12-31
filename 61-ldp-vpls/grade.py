#!/usr/bin/env python3
"""Grade the 61-ldp-vpls lab.

Run on the netlab host, where the lab containers resolve as clab-ml-<id>-<node>:

    python3 grade.py --id 61            # all tasks
    python3 grade.py --id 61 --task 3 4 # selected tasks
    python3 grade.py --id 61 -v         # show the output behind failed checks

The script only runs operational commands (show, ping). It needs sshpass.
Labels are read from both ends of a pseudowire and compared, never matched against fixed values. The
filter, policer and term names are read from the configuration.
Not graded: the 16-entry MAC limit in the middle of Task 4, the explanations, and the policer under load.
"""
import argparse
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

PES = {"vr1": "172.16.0.1", "vr2": "172.16.0.2", "vr7": "172.16.0.7", "vr8": "172.16.0.8"}
PE_IFD = "ge-0/0/5"
INSTANCE, VPLS_ID = "blue-vpls", 100
LIMIT_PE = "vr8"  # flood filter and MAC limits, towards vce3-1
MAC_AGE = 60
CES = {"vce2-1": "10.10.10.21", "vce2-2": "10.10.10.22", "vce2-5": "10.10.10.25", "vce3-1": "10.10.10.31"}
TASKS = [1, 2, 3, 4]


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


def parse_connections(out):
    """show vpls connections (LDP) -> {(neighbor, vpls-id): {status, in, out}}"""
    res = {}
    rows = list(re.finditer(r"^\s*(\d+\.\d+\.\d+\.\d+)\(vpls-id (\d+)\)\s+\S+\s+(\S+)", out, re.M))
    for i, row in enumerate(rows):
        body = out[row.end(): rows[i + 1].start() if i + 1 < len(rows) else len(out)]
        labels = re.search(r"Incoming label: (\d+), Outgoing label: (\d+)", body)
        res[(row.group(1), int(row.group(2)))] = {
            "status": row.group(3), "in": labels.group(1) if labels else None, "out": labels.group(2) if labels else None}
    return res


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

    def connections(self, node):
        return self.lab.run(node, f"show vpls connections instance {INSTANCE}")

    def check_statements(self, task, node, cfg, wanted):
        """One check for a set of statements: name -> pattern."""
        bad = [k for k, pattern in wanted.items() if not active(cfg, pattern)]
        self.check(task, not bad, f"{node}: {INSTANCE} " + ("ok" if not bad else "missing " + ", ".join(bad)), cfg)

    def check_labels(self, task, conns, pairs):
        """The incoming label on one PE must be the outgoing label on the other."""
        for a, b in pairs:
            ca, cb = conns[a].get((PES[b], VPLS_ID)), conns[b].get((PES[a], VPLS_ID))
            ok = ca and cb and ca["in"] and ca["in"] == cb["out"] and ca["out"] == cb["in"]
            got = f"{ca['in']}/{ca['out']} and {cb['in']}/{cb['out']}" if ca and cb else "pseudowire missing"
            self.check(task, ok, f"labels match between {a} and {b} (in/out {got})",
                       self.connections(a) + self.connections(b))

    def check_pings(self, task):
        for ce in CES:
            for peer, addr in CES.items():
                if peer != ce:
                    ok, out = self.lab.ping(ce, addr)
                    self.check(task, ok, f"{ce}: ping {peer} {addr}"
                               + (" (duplicate replies)" if "DUP!" in out else ""), out)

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
        print(f"\nTask 2: {INSTANCE}")
        self.lab.prefetch([(n, c) for n in PES for c in (
            f"show configuration interfaces {PE_IFD} | display set", "show ldp neighbor",
            f"show configuration routing-instances {INSTANCE} | display set",
            f"show vpls connections instance {INSTANCE}")])
        ifd, inst = re.escape(PE_IFD), f"^set routing-instances {INSTANCE}"
        for node in PES:
            cfg = self.config(node, f"interfaces {PE_IFD}")
            ok = (active(cfg, rf"^set interfaces {ifd} encapsulation ethernet-vpls$")
                  and active(cfg, rf"^set interfaces {ifd} unit 0 family vpls\b"))
            self.check(2, ok, f"{node}: {PE_IFD} untagged, ethernet-vpls with family vpls", cfg)
            cfg = self.config(node, f"routing-instances {INSTANCE}")
            self.check_statements(2, node, cfg, {
                "instance-type vpls": rf"{inst} instance-type vpls$",
                f"interface {PE_IFD}.0": rf"{inst} interface {ifd}\.0$",
                f"vpls-id {VPLS_ID}": rf"{inst} protocols vpls vpls-id {VPLS_ID}$",
            })
            out = self.lab.run(node, "show ldp neighbor")
            missing = [lo for n, lo in PES.items()
                       if n != node and not re.search(rf"^{re.escape(lo)}\s+lo0\.0", out, re.M)]
            self.check(2, not missing, f"{node}: targeted LDP neighbors on lo0.0"
                       + (f" (missing {', '.join(missing)})" if missing else ""), out)
        conns = {n: parse_connections(self.connections(n)) for n in PES}
        for node in PES:
            for peer, lo in PES.items():
                if peer != node:
                    c = conns[node].get((lo, VPLS_ID))
                    self.check(2, c and c["status"] == "Up", f"{node}: pseudowire to {peer} ({lo}) is Up "
                               f"({c['status'] if c else 'not configured'})", self.connections(node))
        self.check_labels(2, conns, [(a, b) for a in PES for b in PES if a < b])
        self.check_pings(2)

    # ---- Task 3 ---------------------------------------------------------------------------
    def task3(self):
        print("\nTask 3: flood filter on vr8 (configuration only)")
        cfg = self.config(LIMIT_PE, f"routing-instances {INSTANCE}")
        m = re.search(rf"^set routing-instances {INSTANCE} forwarding-options family vpls flood input (\S+)$", cfg, re.M)
        name = m.group(1) if m and active(cfg, re.escape(m.group(0)) + "$") else None
        self.check(3, name, f"{LIMIT_PE}: flood filter on {INSTANCE} ({name or 'none'})", cfg)
        fw = self.config(LIMIT_PE, "firewall")
        prefix = rf"^set firewall family vpls filter {re.escape(name or '-')} term"
        port = rf"from interface {re.escape(PE_IFD)}\.0$"
        terms = [t for t in dict.fromkeys(re.findall(rf"{prefix} (\S+)", fw, re.M))
                 if active(fw, rf"{prefix} {re.escape(t)} ")]
        policed = [t for t in terms if active(fw, rf"{prefix} {re.escape(t)} {port}")]
        policers = [p for t in policed for p in re.findall(rf"{prefix} {re.escape(t)} then policer (\S+)$", fw, re.M)
                    if active(fw, rf"{prefix} {re.escape(t)} then policer {re.escape(p)}$")]
        self.check(3, policers, f"{LIMIT_PE}: a term matches {PE_IFD}.0 and polices it "
                   f"({', '.join(policers) or 'none'})", fw)
        ok = any(active(fw, rf"^set firewall policer {re.escape(p)} if-exceeding bandwidth-limit (1m|1000k|1000000)( |$)")
                 and active(fw, rf"^set firewall policer {re.escape(p)} then discard$") for p in policers)
        self.check(3, ok, f"{LIMIT_PE}: the policer discards above 1 Mbps", fw)
        ok = any(active(fw, rf"{prefix} {re.escape(t)} then accept$")
                 and not active(fw, rf"{prefix} {re.escape(t)} from ") for t in terms)
        self.check(3, ok, f"{LIMIT_PE}: a term without conditions accepts all other BUM traffic", fw)

    # ---- Task 4 ---------------------------------------------------------------------------
    def task4(self):
        print("\nTask 4: MAC limits on vr8 (end state)")
        cfg = self.config(LIMIT_PE, f"routing-instances {INSTANCE}")
        vpls = rf"^set routing-instances {INSTANCE} protocols vpls"
        sizes = [int(s) for s in re.findall(rf"{vpls} mac-table-size (\d+)$", cfg, re.M)
                 if active(cfg, rf"{vpls} mac-table-size {s}$")]
        self.check(4, sizes and sizes[0] > 16, f"{LIMIT_PE}: MAC table size raised above 16 "
                   f"({sizes[0] if sizes else 'not set'})", cfg)
        self.check(4, active(cfg, rf"{vpls} mac-table-size packet-action drop$"),
                   f"{LIMIT_PE}: new source MACs are dropped when the table is full", cfg)
        self.check(4, active(cfg, rf"{vpls} interface {re.escape(PE_IFD)}\.0 interface-mac-limit 1( |$)"),
                   f"{LIMIT_PE}: {PE_IFD}.0 limited to 1 MAC address", cfg)
        self.check(4, active(cfg, rf"{vpls} mac-table-aging-time {MAC_AGE}$"),
                   f"{LIMIT_PE}: MAC addresses age out after {MAC_AGE} seconds", cfg)
        self.check_pings(4)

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
    ap = argparse.ArgumentParser(description="Grade the 61-ldp-vpls lab")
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
