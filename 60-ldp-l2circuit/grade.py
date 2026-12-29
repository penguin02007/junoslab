#!/usr/bin/env python3
"""Grade the 60-ldp-l2circuit lab.

Run on the netlab host, where the lab containers resolve as clab-ml-<id>-<node>:

    python3 grade.py --id 60            # all tasks
    python3 grade.py --id 60 --task 3 4 # selected tasks
    python3 grade.py --id 60 -v         # show the output behind failed checks

The script only runs operational commands (show, ping). It needs sshpass.
Nothing is compared with MAC addresses or fixed label values: labels are read from both ends of a
circuit and checked against each other. The explanations asked for in Task 4 are not graded.
"""
import argparse
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

PES = {"vr1": "172.16.0.1", "vr2": "172.16.0.2", "vr8": "172.16.0.8"}
# VC ID (= VLAN) -> the two PEs at its ends
CIRCUITS = {512: ("vr1", "vr8"), 513: ("vr1", "vr2"), 514: ("vr8", "vr2")}
PE_IFD = "ge-0/0/5"
# CE -> {VLAN: own address}; loopbacks from topology.yml
CE_VLANS = {
    "vce4-1": {512: "10.4.12.1", 513: "10.4.13.1"},
    "vce4-2": {512: "10.4.12.2", 514: "10.4.23.2"},
    "vce4-3": {513: "10.4.13.3", 514: "10.4.23.3"},
}
CE_LOOPBACK = {"vce4-1": "10.4.255.1", "vce4-2": "10.4.255.2", "vce4-3": "10.4.255.3"}
JUMBO_PE, JUMBO_MTU = "vr1", 9192
# The other PEs keep a default MTU on ge-0/0/5, which shows as one of two values:
#   1522: no `mtu` statement (the answer deletes and rebuilds the port). A flexible-vlan-tagging
#         port adds room for two VLAN tags to the Junos default: 1514 + 2 x 4.
#   1514: netlab's own `mtu 1514`, if the port was edited instead of rebuilt.
DEFAULT_MTUS = (1514, 1522)
# Signaled l2circuit MTU = interface MTU - 22: 14-byte Ethernet header + two 4-byte VLAN tags.
# The expected received MTU is computed from the remote PE's actual interface MTU.
L2CKT_OVERHEAD = 22
TASKS = [1, 2, 3, 4]


def circuits_of(node):
    return {vc: next(p for p in ends if p != node) for vc, ends in CIRCUITS.items() if node in ends}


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


def parse_l2circuit(out):
    """show l2circuit connections -> {(neighbor, vc): {status, in, out}}"""
    res = {}
    for block in re.split(r"^Neighbor: ", out, flags=re.M)[1:]:
        nbr = block.split()[0]
        rows = list(re.finditer(r"^\s*(\S+)\(vc (\d+)\)\s+\S+\s+(\S+)", block, re.M))
        for i, row in enumerate(rows):
            body = block[row.end(): rows[i + 1].start() if i + 1 < len(rows) else len(block)]
            labels = re.search(r"Incoming label: (\d+), Outgoing label: (\d+)", body)
            res[(nbr, int(row.group(2)))] = {
                "ifl": row.group(1), "status": row.group(3),
                "in": labels.group(1) if labels else None, "out": labels.group(2) if labels else None,
            }
    return res


def ldp_mtu(out, vc):
    """show ldp database session X l2circuit extensive -> (input MTU, output MTU) for one VC."""
    found = {}
    for direction, body in re.findall(r"^(Input|Output) label database.*?\n(.*?)(?=^(?:Input|Output) label database|\Z)",
                                      out, re.M | re.S):
        m = re.search(rf"VC {vc}\b.*?MTU: (\d+)", body, re.S)
        found[direction] = int(m.group(1)) if m else None
    return found.get("Input"), found.get("Output")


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

    def l2circuit(self, node):
        return self.lab.run(node, "show l2circuit connections")

    def check_circuits_up(self, task, vcs=None):
        self.lab.prefetch([(n, "show l2circuit connections") for n in PES])
        for node in PES:
            out = self.l2circuit(node)
            conns = parse_l2circuit(out)
            for vc, peer in circuits_of(node).items():
                if vcs and vc not in vcs:
                    continue
                c = conns.get((PES[peer], vc))
                ok = c and c["status"] == "Up" and c["ifl"] == f"{PE_IFD}.{vc}"
                got = f"{c['ifl']} {c['status']}" if c else "not configured"
                self.check(task, ok, f"{node}: VC {vc} to {peer} ({PES[peer]}) is Up ({got})", out)

    def check_ce_pings(self, task, vlans=None):
        for ce, units in CE_VLANS.items():
            for vlan, own in units.items():
                if vlans and vlan not in vlans:
                    continue
                peer = next(c for c, u in CE_VLANS.items() if c != ce and vlan in u)
                ok, out = self.lab.ping(ce, CE_VLANS[peer][vlan])
                self.check(task, ok, f"{ce}: ping {peer} {CE_VLANS[peer][vlan]} on VLAN {vlan}", out)
                ok, out = self.lab.ping(ce, CE_LOOPBACK[peer], source=CE_LOOPBACK[ce])
                self.check(task, ok, f"{ce}: ping {peer} loopback {CE_LOOPBACK[peer]} "
                                     f"source {CE_LOOPBACK[ce]} (over VLAN {vlan})", out)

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
        for node in PES:
            cfg = self.config(node, f"interfaces {PE_IFD}")
            ifd = re.escape(PE_IFD)
            self.check(2, active(cfg, rf"^set interfaces {ifd} (flexible-)?vlan-tagging$"),
                       f"{node}: {PE_IFD} VLAN tagging", cfg)
            self.check(2, active(cfg, rf"^set interfaces {ifd} encapsulation flexible-ethernet-services$"),
                       f"{node}: {PE_IFD} encapsulation flexible-ethernet-services", cfg)
            terse = self.lab.run(node, f"show interfaces {PE_IFD} terse")
            for vc in circuits_of(node):
                ok = (active(cfg, rf"^set interfaces {ifd} unit {vc} encapsulation vlan-ccc$")
                      and active(cfg, rf"^set interfaces {ifd} unit {vc} vlan-id {vc}$"))
                self.check(2, ok, f"{node}: unit {vc} vlan-ccc, vlan-id {vc}", cfg)
                self.check(2, re.search(rf"^{ifd}\.{vc}\s+up\s+up\s+ccc", terse, re.M),
                           f"{node}: {PE_IFD}.{vc} up/up, family ccc", terse)

    # ---- Task 3 ---------------------------------------------------------------------------
    def task3(self):
        print("\nTask 3: l2circuits")
        self.lab.prefetch([(n, "show ldp neighbor") for n in PES]
                          + [(n, "show configuration protocols l2circuit | display set") for n in PES])
        for node in PES:
            out = self.lab.run(node, "show ldp neighbor")
            peers = sorted({p for p in circuits_of(node).values()})
            missing = [p for p in peers if not re.search(rf"^{re.escape(PES[p])}\s+lo0\.0", out, re.M)]
            self.check(3, not missing, f"{node}: targeted LDP neighbors {', '.join(PES[p] for p in peers)} on lo0.0"
                       + (f" (missing {', '.join(PES[p] for p in missing)})" if missing else ""), out)
            cfg = self.config(node, "protocols l2circuit")
            for vc, peer in circuits_of(node).items():
                ok = active(cfg, rf"neighbor {re.escape(PES[peer])} interface {re.escape(PE_IFD)}\.{vc} "
                                 rf"virtual-circuit-id {vc}$")
                self.check(3, ok, f"{node}: l2circuit to {PES[peer]} on {PE_IFD}.{vc}, VC ID {vc}", cfg)
        self.check_circuits_up(3)
        self.check_ce_pings(3)

    # ---- Task 4 ---------------------------------------------------------------------------
    def task4(self):
        print("\nTask 4: labels and jumbo MTU on vr1")
        jumbo_vcs = circuits_of(JUMBO_PE)
        self.lab.prefetch([(n, f"show interfaces {PE_IFD} | match Link-level") for n in PES]
                          + [(n, "show configuration protocols l2circuit | display set") for n in PES]
                          + [(JUMBO_PE, f"show ldp database session {PES[p]} l2circuit extensive")
                             for p in jumbo_vcs.values()])
        # Interface MTUs: jumbo on vr1, a default value elsewhere.
        ifd_mtu = {}
        for node in PES:
            out = self.lab.run(node, f"show interfaces {PE_IFD} | match Link-level")
            m = re.search(r"MTU: (\d+)", out)
            ifd_mtu[node] = mtu = int(m.group(1)) if m else None
            if node == JUMBO_PE:
                self.check(4, mtu == JUMBO_MTU, f"{node}: {PE_IFD} MTU {mtu} (expected {JUMBO_MTU})", out)
            else:
                self.check(4, mtu in DEFAULT_MTUS,
                           f"{node}: {PE_IFD} MTU {mtu} (expected a default: "
                           f"{' or '.join(map(str, DEFAULT_MTUS))})", out)
        # vr1 still signals the jumbo MTU and receives each peer's own: the mismatch is ignored, not removed.
        for vc, peer in jumbo_vcs.items():
            out = self.lab.run(JUMBO_PE, f"show ldp database session {PES[peer]} l2circuit extensive")
            rx, tx = ldp_mtu(out, vc)
            want_tx = JUMBO_MTU - L2CKT_OVERHEAD
            want_rx = ifd_mtu[peer] - L2CKT_OVERHEAD if ifd_mtu[peer] else None
            self.check(4, want_rx and (rx, tx) == (want_rx, want_tx),
                       f"{JUMBO_PE}: VC {vc} signals MTU {tx}, receives {rx} from {peer} "
                       f"(expected {want_tx}/{want_rx}: interface MTUs {JUMBO_MTU}/{ifd_mtu[peer]} - {L2CKT_OVERHEAD})", out)
        # ignore-mtu-mismatch on both ends of the vr1 circuits; no per-circuit mtu override anywhere.
        for vc, (a, b) in CIRCUITS.items():
            if JUMBO_PE not in (a, b):
                continue
            for node, peer in ((a, b), (b, a)):
                cfg = self.config(node, "protocols l2circuit")
                ok = active(cfg, rf"neighbor {re.escape(PES[peer])} interface {re.escape(PE_IFD)}\.{vc} "
                                 r"ignore-mtu-mismatch$")
                self.check(4, ok, f"{node}: VC {vc} ignore-mtu-mismatch", cfg)
        for node in PES:
            cfg = self.config(node, "protocols l2circuit")
            ok = not active(cfg, r"interface \S+ mtu \d+$")
            self.check(4, ok, f"{node}: no per-circuit mtu override", cfg)
        # Labels: what one end receives is what the other end sends.
        self.check_circuits_up(4)
        for vc, (a, b) in CIRCUITS.items():
            ca = parse_l2circuit(self.l2circuit(a)).get((PES[b], vc))
            cb = parse_l2circuit(self.l2circuit(b)).get((PES[a], vc))
            ok = ca and cb and ca["in"] and ca["in"] == cb["out"] and ca["out"] == cb["in"]
            got = (f"{a} in/out {ca['in']}/{ca['out']}, {b} in/out {cb['in']}/{cb['out']}"
                   if ca and cb else "circuit missing")
            self.check(4, ok, f"VC {vc}: labels match across {a} and {b} ({got})",
                       self.l2circuit(a) + self.l2circuit(b))
        self.check_ce_pings(4, vlans=set(jumbo_vcs))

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
    ap = argparse.ArgumentParser(description="Grade the 60-ldp-l2circuit lab")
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
