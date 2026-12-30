#!/usr/bin/env python3
"""Grade the 65-evpn-vlan-based lab.

Run on the netlab host, where the lab containers resolve as clab-ml-<id>-<node>:

    python3 grade.py --id 65            # all tasks
    python3 grade.py --id 65 --task 3 5 # selected tasks
    python3 grade.py --id 65 -v         # show the output behind failed checks

The script only runs operational commands (show, ping). It needs sshpass.
Values the readme leaves open (ESIs, LACP system IDs, unit numbers, the instance VLAN) are read
from the devices and checked for consistency, not compared with answer.md.
Task 7 (failover) and the explanations asked for in Task 6 are not graded. Task 8 checks the
duplicate MAC detection settings and that no MAC is currently suppressed; it doesn't trigger a flap.
"""
import argparse
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

PES = {"vr1": "172.16.0.1", "vr2": "172.16.0.2", "vr7": "172.16.0.7", "vr8": "172.16.0.8"}
RR = "172.16.0.10"
# C8: all-active ESI-LAG sites. PE -> site
SITE = {"vr1": 1, "vr8": 1, "vr2": 2, "vr7": 2}
SITE_PES = {1: ("vr1", "vr8"), 2: ("vr2", "vr7")}
SITE_CE = {1: "vce8-1", 2: "vce8-2"}
DF = {1: "vr8", 2: "vr7"}  # Task 6: required designated forwarder per C8 site
NULL_ESI = "00:00:00:00:00:00:00:00:00:00"
CES = {"vce8-1": "192.168.100.1", "vce8-2": "192.168.100.2"}  # C8, used by the Task 3 LACP checks
C8 = {"vce8-1": "192.168.100.1", "vce8-2": "192.168.100.2"}
C9 = {"vce9-1": "192.168.100.1", "vce9-2": "192.168.100.2"}
C9_PES = {"vr1": "vce9-1", "vr7": "vce9-2"}  # single-homed on ge-0/0/6
TASKS = [1, 2, 3, 4, 5, 6, 8]  # Task 7 (failover) is not graded
CE_IFD = {"vce8-1": "ae0", "vce8-2": "ae0", "vce9-1": "ge-0/0/5", "vce9-2": "ge-0/0/5"}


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

    def ping(self, node, dest, instance=None, count=3):
        cmd = f"ping {dest} count {count} rapid" + (f" routing-instance {instance}" if instance else "")
        for attempt in range(2):  # retry once: on a loaded host the first packet can be lost to ARP
            out = self.run(node, cmd, cache=False)
            m = re.search(r"(\d+) packets transmitted, (\d+) packets received", out)
            ok = bool(m) and m.group(2) != "0" and m.group(1) == m.group(2) and "DUP!" not in out
            if ok or "DUP!" in out:
                break
        return ok, out


class Grader:
    def __init__(self, lab):
        self.lab = lab
        self.results = {}  # task -> list of (ok, text)

    def check(self, task, ok, text, evidence=""):
        self.results.setdefault(task, []).append(bool(ok))
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {text}")
        if not ok and self.lab.verbose and evidence:
            for line in evidence.strip().splitlines()[:15]:
                print(f"         | {line}")

    def config(self, node, path):
        return self.lab.run(node, f"show configuration {path} | display set")

    def esi(self, node):
        """ESI configured on ae0 or one of its units, or None."""
        m = re.search(r" esi ((?:[0-9a-f]{2}:){9}[0-9a-f]{2})\b", self.config(node, "interfaces ae0"), re.I)
        return m.group(1).lower() if m else None

    def sysid(self, node):
        m = re.search(r"lacp system-id (\S+)", self.config(node, "interfaces ae0"))
        return m.group(1).lower() if m else None

    def instance(self, node, name):
        return self.config(node, f"routing-instances {name}")

    def ce_mac(self, ce):
        out = self.lab.run(ce, f"show interfaces {CE_IFD[ce]} | match \"Current address\"")
        m = re.search(r"Current address: ((?:[0-9a-f]{2}:){5}[0-9a-f]{2})", out, re.I)
        return m.group(1).lower() if m else None

    def check_instance(self, task, node, name, lo, rd_suffix, target, ifd):
        cfg = self.instance(node, name)
        checks = {
            "instance-type evpn": "instance-type evpn" in cfg,
            f"interface {ifd}.<unit>": re.search(rf"{name} interface {re.escape(ifd)}\.\d+", cfg),
            f"RD {lo}:{rd_suffix}": f"route-distinguisher {lo}:{rd_suffix}" in cfg,
            target: f"vrf-target {target}" in cfg,
        }
        bad = [k for k, v in checks.items() if not v]
        self.check(task, not bad, f"{node}: {name} " + ("ok" if not bad else "missing " + ", ".join(bad)), cfg)
        m = re.search(rf"{name} vlan-id (\d+)", cfg)
        return m.group(1) if m else None

    def ping_pair(self, task, ces):
        for ce in ces:
            for dest in [a for c, a in ces.items() if c != ce]:
                ok, out = self.lab.ping(ce, dest)
                self.check(task, ok, f"{ce}: ping {dest}" + (" (duplicate replies)" if "DUP!" in out else ""), out)

    # ---- Task 4 ---------------------------------------------------------------------------
    def task4(self):
        print("\nTask 4: EVPN instance C8-evpn")
        self.lab.prefetch([(n, "show configuration routing-instances C8-evpn | display set") for n in PES])
        vlans = {n: self.check_instance(4, n, "C8-evpn", lo, 800, "target:65000:800", "ae0")
                 for n, lo in PES.items()}
        found = ", ".join(f"{n} {v or 'none'}" for n, v in vlans.items())
        self.check(4, None not in vlans.values() and len(set(vlans.values())) == 1,
                   f"all PEs use the same C8-evpn vlan-id ({found})")
        self.ping_pair(4, C8)

    # ---- Task 5 ---------------------------------------------------------------------------
    def task5(self):
        print("\nTask 5: EVPN instance C9-evpn")
        vlans = {n: self.check_instance(5, n, "C9-evpn", PES[n], 900, "target:65000:900", "ge-0/0/6")
                 for n in C9_PES}
        found = ", ".join(f"{n} {v or 'none'}" for n, v in vlans.items())
        self.check(5, None not in vlans.values() and len(set(vlans.values())) == 1,
                   f"vr1 and vr7 use the same C9-evpn vlan-id ({found})")
        self.ping_pair(5, C9)
        # C8 and C9 share 192.168.100.0/24, so each instance must hold only its own customer's MACs.
        macs = {ce: self.ce_mac(ce) for ce in list(C8) + list(C9)}
        for name, own, other in (("C8-evpn", C8, C9), ("C9-evpn", C9, C8)):
            db = self.lab.run("vr1", f"show evpn database instance {name}")
            ok = all(macs[c] and macs[c] in db for c in own) and not any(macs[c] and macs[c] in db for c in other)
            self.check(5, ok, f"vr1: {name} holds only the MACs of {', '.join(own)}", db)

    # ---- Task 6 ---------------------------------------------------------------------------
    def task6(self):
        print("\nTask 6: EVPN state (explanations not graded)")
        # Preference-based DF election on both segments: vR8 for site 1, vR7 for site 2.
        for site, pes in SITE_PES.items():
            want = PES[DF[site]]
            for node in pes:
                cfg = self.config(node, "interfaces ae0")
                self.check(6, "esi df-election-type preference" in cfg,
                           f"{node}: ae0 ESI uses preference DF election", cfg)
                out = self.lab.run(node, "show evpn instance C8-evpn extensive")
                esi = self.esi(node) or NULL_ESI
                m = re.search(rf"ESI: {esi}.*?Designated forwarder: ([\d.]+)", out, re.S)  # ", Preference: N" may follow
                df = m.group(1) if m else "none"
                self.check(6, df == want, f"{node}: C8 site {site} DF is {df} (expected {want})", out)
        # Fresh traffic so the MACs are in the EVPN database even when Task 6 runs on its own.
        for ces in (C8, C9):
            for ce in ces:
                for dest in [a for c, a in ces.items() if c != ce]:
                    self.lab.ping(ce, dest)
        db = self.lab.run("vr1", "show evpn database instance C8-evpn")
        for site, ce in SITE_CE.items():
            mac, esi = self.ce_mac(ce), self.esi(SITE_PES[site][0]) or NULL_ESI
            ok = mac and re.search(rf"{mac}\s+{esi}", db)
            self.check(6, ok, f"vr1: {ce} learned from ESI {esi}", db)
        db = self.lab.run("vr1", "show evpn database instance C9-evpn")
        mac = self.ce_mac("vce9-2")
        self.check(6, mac and re.search(rf"{mac}\s+{re.escape(PES['vr7'])}", db),
                   f"vr1: vce9-2 learned from PE {PES['vr7']}", db)
        routes = self.lab.run("vr1", "show route table bgp.evpn.0")
        types = sorted(set(re.findall(r"^([1-5]):", routes, re.M)))
        self.check(6, {"1", "2", "3", "4"} <= set(types), f"vr1: EVPN route types present {', '.join(types)}", routes)

    # ---- Task 1 ---------------------------------------------------------------------------
    def task1(self):
        print("\nTask 1: MPLS underlay")
        cmds = [(n, "show route table inet.3 protocol ldp terse") for n in list(PES) + ["vrr"]]
        self.lab.prefetch(cmds)
        for node in list(PES) + ["vrr"]:
            out = self.lab.run(node, "show route table inet.3 protocol ldp terse")
            want = [lo for n, lo in PES.items() if n != node]
            missing = [lo for lo in want if f"{lo}/32" not in out]
            self.check(1, not missing, f"{node}: LDP /32 to {', '.join(want)}"
                       + (f" (missing {', '.join(missing)})" if missing else ""), out)

    # ---- Task 2 ---------------------------------------------------------------------------
    def task2(self):
        print("\nTask 2: BGP EVPN signaling")
        for node in PES:
            out = self.lab.run(node, f"show bgp neighbor {RR}")
            m = re.search(r"NLRI for this session: (.*)", out)
            nlri = m.group(1).strip() if m else "session down"
            self.check(2, "evpn" in nlri and "inet-unicast" in nlri, f"{node}: NLRI to vRR = {nlri}", out)
        for node, lo in PES.items():
            out = self.lab.run("vrr", f"show bgp neighbor {lo}")
            m = re.search(r"NLRI for this session: (.*)", out)
            nlri = m.group(1).strip() if m else "session down"
            self.check(2, "evpn" in nlri and "inet-unicast" in nlri, f"vrr: NLRI to {node} = {nlri}", out)

    # ---- Task 3 ---------------------------------------------------------------------------
    def task3(self):
        print("\nTask 3: all-active multihoming for C8")
        self.lab.prefetch([(n, "show configuration interfaces ae0 | display set") for n in PES]
                          + [(n, "show lacp interfaces ae0") for n in list(PES) + list(CES)])
        for node in SITE:
            cfg = self.config(node, "interfaces ae0")
            esi = self.esi(node)
            self.check(3, esi and esi != NULL_ESI, f"{node}: ae0 ESI {esi or 'none'}", cfg)
            self.check(3, "esi all-active" in cfg, f"{node}: ae0 esi all-active", cfg)
            self.check(3, self.sysid(node), f"{node}: LACP system-id {self.sysid(node) or 'none'}", cfg)
            lacp = self.lab.run(node, "show lacp interfaces ae0")
            self.check(3, re.search(r"ge-0/0/5\s+Current.*Collecting distributing", lacp),
                       f"{node}: ge-0/0/5 collecting distributing", lacp)
        for site, (a, b) in SITE_PES.items():
            esis, ids = (self.esi(a), self.esi(b)), (self.sysid(a), self.sysid(b))
            self.check(3, esis[0] and esis[0] == esis[1], f"site {site}: {a} and {b} use the same ESI")
            self.check(3, ids[0] and ids[0] == ids[1], f"site {site}: {a} and {b} use the same LACP system-id")
        site_esis = [self.esi(pes[0]) for pes in SITE_PES.values()]
        self.check(3, site_esis[0] != site_esis[1], "site 1 and site 2 use different ESIs")
        for ce in CES:
            lacp = self.lab.run(ce, "show lacp interfaces ae0")
            up = re.findall(r"(ge-0/0/[56])\s+Current.*Collecting distributing", lacp)
            self.check(3, len(set(up)) == 2, f"{ce}: both uplinks in ae0 ({', '.join(sorted(set(up))) or 'none'})", lacp)

    # ---- Task 8 ---------------------------------------------------------------------------
    DMD = {"detection-threshold": "3", "detection-window": "60", "auto-recovery-time": "5"}

    def task8(self):
        print("\nTask 8: MAC flap suppression")
        pairs = [(n, "C8-evpn") for n in PES] + [(n, "C9-evpn") for n in C9_PES]
        self.lab.prefetch([(n, f"show configuration routing-instances {i} | display set") for n, i in pairs]
                          + [(n, "show evpn database state duplicate") for n in PES])
        for node, inst in pairs:
            cfg = self.instance(node, inst)
            got = dict(re.findall(r"duplicate-mac-detection (\S+) (\S+)", cfg))
            ok = all(got.get(k) == v for k, v in self.DMD.items())
            shown = ", ".join(f"{k} {got.get(k, '-')}" for k in self.DMD)
            self.check(8, ok, f"{node}: {inst} duplicate-mac-detection {shown}", cfg)
        for node in PES:
            out = self.lab.run(node, "show evpn database state duplicate")
            # a 6-byte MAC, not the first bytes of a 10-byte ESI in the "Active source" column
            macs = re.findall(r"(?<![0-9a-f:])(?:[0-9a-f]{2}:){5}[0-9a-f]{2}(?![0-9a-f:])", out, re.I)
            ok = "error" not in out.lower() and not macs
            self.check(8, ok, f"{node}: no suppressed MAC ({', '.join(sorted(set(macs))) or 'none'})", out)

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
    ap = argparse.ArgumentParser(description="Grade the 65-evpn-vlan-based lab")
    ap.add_argument("--id", required=True, help="netlab multilab ID (containers are clab-ml-<id>-<node>)")
    ap.add_argument("--task", type=int, nargs="*", choices=TASKS, help="tasks to grade (default: 1-6 and 8)")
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
