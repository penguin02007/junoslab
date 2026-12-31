#!/usr/bin/env python3
"""Grade the 62-ldp-vpls-multihoming lab.

Run on the netlab host, where the lab containers resolve as clab-ml-<id>-<node>:

    python3 grade.py --id 62            # all tasks
    python3 grade.py --id 62 --task 3 4 # selected tasks
    python3 grade.py --id 62 -v         # show the output behind failed checks

The script only runs operational commands (show, ping). It needs sshpass.
Labels are read from both ends of a pseudowire and compared, never matched against fixed values.
Task 5 (redundancy test) and the explanations asked for in Tasks 4 and 6 are not graded. Run it with vr7 in service.
"""
import argparse
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

PES = {"vr1": "172.16.0.1", "vr2": "172.16.0.2", "vr7": "172.16.0.7", "vr8": "172.16.0.8"}
PRIMARY, BACKUP = PES["vr7"], PES["vr8"]  # site S2
REMOTE_PES = ("vr1", "vr2")
S2_PES = ("vr7", "vr8")  # PEs of the dual-homed vce6-2
PE_IFD = "ge-0/0/5"
INSTANCE, VPLS_ID = "C6-vpls", 700
S2_MAC_LIMIT = 100  # vce6-2: per attachment circuit unit on S2_PES
S3_PE, S3_TABLE_SIZE = "vr2", 200  # vce6-3: MAC table of the instance on its PE
S1_PE, S1_MAC_AGE = "vr1", 600  # vce6-1: aging time, no limit
VLANS = {700: "10.6.70", 701: "10.6.71"}
CES = {"vce6-1": 1, "vce6-2": 2, "vce6-3": 3}  # CE -> host address in each VLAN
# PE -> {neighbor: pseudowire status while vr7 is in service}
EXPECTED = {
    "vr1": {PES["vr2"]: "Up", PRIMARY: "Up", BACKUP: "BK"},
    "vr2": {PES["vr1"]: "Up", PRIMARY: "Up", BACKUP: "BK"},
    "vr7": {PES["vr1"]: "Up", PES["vr2"]: "Up"},
    "vr8": {PES["vr1"]: "OL", PES["vr2"]: "OL"},
}
TASKS = [1, 2, 3, 4, 6]  # Task 5 (redundancy test) is not graded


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
        for ce, host in CES.items():
            for peer, phost in CES.items():
                if peer != ce:
                    for vlan, net in VLANS.items():
                        ok, out = self.lab.ping(ce, f"{net}.{phost}")
                        self.check(task, ok, f"{ce}: ping {peer} {net}.{phost} on VLAN {vlan}"
                                   + (" (duplicate replies)" if "DUP!" in out else ""), out)

    def check_no_stp(self, task, node):
        cfg = self.config(node, "protocols")
        self.check(task, cfg.strip() and not active(cfg, r"^set protocols [rmv]?stp( |$)"), f"{node}: no spanning tree", cfg)

    def check_mac_limit(self, task):
        """vce6-2: interface limits on vr7 and vr8. vce6-3: table size on vr2. vce6-1: aging time on vr1."""
        self.lab.prefetch([(n, f"show configuration routing-instances {INSTANCE} | display set") for n in PES])
        vpls = rf"^set routing-instances {INSTANCE} protocols vpls"
        for node in S2_PES:
            cfg = self.config(node, f"routing-instances {INSTANCE}")
            for vlan in VLANS:
                limit = rf"{vpls} interface {re.escape(PE_IFD)}\.{vlan} interface-mac-limit"
                self.check(task, active(cfg, rf"{limit} {S2_MAC_LIMIT}( |$)"),
                           f"{node}: {PE_IFD}.{vlan} limited to {S2_MAC_LIMIT} MACs", cfg)
                self.check(task, active(cfg, rf"{limit} (\d+ )?packet-action drop$"),
                           f"{node}: {PE_IFD}.{vlan} drops new MACs at the limit", cfg)
            self.check(task, cfg.strip() and not active(cfg, rf"{vpls} (mac-table-size|interface-mac-limit)( |$)"),
                       f"{node}: no MAC limit for the whole instance", cfg)
        cfg = self.config(S3_PE, f"routing-instances {INSTANCE}")
        self.check(task, active(cfg, rf"{vpls} mac-table-size {S3_TABLE_SIZE}( |$)"),
                   f"{S3_PE}: MAC table limited to {S3_TABLE_SIZE} entries", cfg)
        self.check(task, active(cfg, rf"{vpls} mac-table-size (\d+ )?packet-action drop$"),
                   f"{S3_PE}: drops new MACs when the table is full", cfg)
        cfg = self.config(S1_PE, f"routing-instances {INSTANCE}")
        self.check(task, cfg.strip() and not active(cfg, rf"{vpls} .*?(mac-table-size|interface-mac-limit)( |$)"),
                   f"{S1_PE}: no MAC limit", cfg)
        self.check(task, active(cfg, rf"{vpls} mac-table-aging-time {S1_MAC_AGE}$"),
                   f"{S1_PE}: MAC addresses age out after {S1_MAC_AGE} seconds", cfg)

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
        print("\nTask 2: attachment circuits")
        self.lab.prefetch([(n, f"show configuration interfaces {PE_IFD} | display set") for n in PES]
                          + [(n, f"show interfaces {PE_IFD} terse") for n in PES])
        ifd = re.escape(PE_IFD)
        for node in PES:
            cfg = self.config(node, f"interfaces {PE_IFD}")
            terse = self.lab.run(node, f"show interfaces {PE_IFD} terse")
            for vlan in VLANS:
                ok = (active(cfg, rf"^set interfaces {ifd} unit {vlan} encapsulation vlan-vpls$")
                      and active(cfg, rf"^set interfaces {ifd} unit {vlan} vlan-id {vlan}$"))
                self.check(2, ok, f"{node}: unit {vlan} vlan-vpls, vlan-id {vlan}", cfg)
                self.check(2, re.search(rf"^{ifd}\.{vlan}\s+up\s+up\s+vpls", terse, re.M),
                           f"{node}: {PE_IFD}.{vlan} up/up, family vpls", terse)

    # ---- Task 3 ---------------------------------------------------------------------------
    def task3(self):
        print(f"\nTask 3: {INSTANCE}")
        self.lab.prefetch([(n, c) for n in PES for c in (
            f"show configuration routing-instances {INSTANCE} | display set",
            "show configuration protocols | display set", "show ldp neighbor")])
        inst = f"^set routing-instances {INSTANCE}"
        for node in PES:
            cfg = self.config(node, f"routing-instances {INSTANCE}")
            self.check_statements(3, node, cfg, {
                "instance-type vpls": rf"{inst} instance-type vpls$",
                "vlan-id all": rf"{inst} vlan-id all$",
                f"vpls-id {VPLS_ID}": rf"{inst} protocols vpls vpls-id {VPLS_ID}$",
                "encapsulation-type ethernet-vlan": rf"{inst} protocols vpls encapsulation-type ethernet-vlan$",
                **{f"interface {PE_IFD}.{v}": rf"{inst} interface {re.escape(PE_IFD)}\.{v}$" for v in VLANS},
            })
            self.check_no_stp(3, node)
            out = self.lab.run(node, "show ldp neighbor")
            missing = [lo for lo in EXPECTED[node] if not re.search(rf"^{re.escape(lo)}\s+lo0\.0", out, re.M)]
            self.check(3, not missing, f"{node}: targeted LDP neighbors on lo0.0"
                       + (f" (missing {', '.join(missing)})" if missing else ""), out)
        nbr = rf"{inst} protocols vpls neighbor"
        for node in REMOTE_PES:
            cfg = self.config(node, f"routing-instances {INSTANCE}")
            self.check(3, active(cfg, rf"{nbr} {re.escape(PRIMARY)} backup-neighbor {re.escape(BACKUP)}( |$)"),
                       f"{node}: vr7 is the primary neighbor and vr8 its backup", cfg)
            self.check(3, active(cfg, rf"{nbr} {re.escape(PRIMARY)} revert-time 60( |$)"),
                       f"{node}: waits 60 seconds before switching back to vr7", cfg)
        for node, other in (("vr7", BACKUP), ("vr8", PRIMARY)):
            cfg = self.config(node, f"routing-instances {INSTANCE}")
            self.check(3, cfg.strip() and not active(cfg, rf"{nbr} {re.escape(other)}( |$)"),
                       f"{node}: {other} is not a VPLS neighbor", cfg)
        self.check_pings(3)

    # ---- Task 4 ---------------------------------------------------------------------------
    def task4(self):
        print("\nTask 4: pseudowire state (explanations not graded)")
        self.lab.prefetch([(n, f"show vpls connections instance {INSTANCE}") for n in PES])
        conns = {n: parse_connections(self.connections(n)) for n in PES}
        for node, peers in EXPECTED.items():
            for lo, want in peers.items():
                c = conns[node].get((lo, VPLS_ID))
                self.check(4, c and c["status"] == want, f"{node}: pseudowire to {lo} is {want} "
                           f"({c['status'] if c else 'not configured'})", self.connections(node))
        self.check_labels(4, conns, [("vr1", "vr2"), ("vr1", "vr7"), ("vr2", "vr7")])

    # ---- Task 6 ---------------------------------------------------------------------------
    def task6(self):
        print("\nTask 6: MAC table control for each site (explanation not graded)")
        self.check_mac_limit(6)
        self.check_pings(6)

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
    ap = argparse.ArgumentParser(description="Grade the 62-ldp-vpls-multihoming lab")
    ap.add_argument("--id", required=True, help="netlab multilab ID (containers are clab-ml-<id>-<node>)")
    ap.add_argument("--task", type=int, nargs="*", choices=TASKS, help="tasks to grade (default: 1-4 and 6)")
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
