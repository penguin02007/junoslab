#!/usr/bin/env python3
"""Grade the 66-evpn-vlan-bundle lab.

Run on the netlab host, where the lab containers resolve as clab-ml-<id>-<node>:

    python3 grade.py --id 66            # all tasks
    python3 grade.py --id 66 --task 3 5 # selected tasks
    python3 grade.py --id 66 -v         # show the output behind failed checks

The script only runs operational commands (show, ping). It needs sshpass.
Values the readme leaves open (ESIs, LACP system IDs) are read from the devices and checked for
consistency, not compared with answer.md.
Task 7 grades the preference-based DF election in steady state; the link failure test and the
explanations asked for in Task 6 are not graded.
"""
import argparse
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

PES = {"vr1": "172.16.0.1", "vr2": "172.16.0.2", "vr7": "172.16.0.7", "vr8": "172.16.0.8"}
RR = "172.16.0.10"
SITE = {"vr1": 1, "vr8": 1, "vr2": 2, "vr7": 2}
SITE_PES = {1: ("vr1", "vr8"), 2: ("vr2", "vr7")}
SITE_CE = {1: "vce11-1", 2: "vce11-2"}
NULL_ESI = "00:00:00:00:00:00:00:00:00:00"
INSTANCE, RD_SUFFIX, TARGET = "C11-evpn", 1100, "target:65000:1100"
UNTAGGED = {"vce11-1": "10.11.0.1", "vce11-2": "10.11.0.2"}  # unit 0, native VLAN, sent untagged
TAGGED = {1101: {"vce11-1": "10.11.1.1", "vce11-2": "10.11.1.2"},  # tagged units on both CEs
          1102: {"vce11-1": "10.11.2.1", "vce11-2": "10.11.2.2"}}
TASKS = [1, 2, 3, 4, 5, 6, 7]  # Task 7: the DF election is graded, the link failure is not
# CE uplink -> PE at the other end (topology.yml)
UPLINK_PE = {"vce11-1": {"ge-0/0/5": "vr1", "ge-0/0/6": "vr8"},
             "vce11-2": {"ge-0/0/5": "vr2", "ge-0/0/6": "vr7"}}
DF = {1: "vr8", 2: "vr7"}      # Task 7: designated forwarder (highest preference) per site
BACKUP = {1: "vr1", 2: "vr2"}  # Task 7: backup forwarder per site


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
        m = re.search(r" esi ((?:[0-9a-f]{2}:){9}[0-9a-f]{2})\b", self.config(node, "interfaces ae0"), re.I)
        return m.group(1).lower() if m else None

    def sysid(self, node):
        m = re.search(r"lacp system-id (\S+)", self.config(node, "interfaces ae0"))
        return m.group(1).lower() if m else None

    def ce_mac(self, ce):
        out = self.lab.run(ce, "show interfaces ae0 | match \"Current address\"")
        m = re.search(r"Current address: ((?:[0-9a-f]{2}:){5}[0-9a-f]{2})", out, re.I)
        return m.group(1).lower() if m else None

    # ---- Task 1 ---------------------------------------------------------------------------
    def task1(self):
        print("\nTask 1: OSPF and LDP underlay")
        nodes = list(PES) + ["vrr"]
        self.lab.prefetch([(n, "show ospf neighbor") for n in nodes]
                          + [(n, "show route table inet.3 protocol ldp terse") for n in nodes])
        for node in nodes:
            out = self.lab.run(node, "show ospf neighbor")
            states = re.findall(r"^\d+\.\d+\.\d+\.\d+\s+\S+\s+(\S+)", out, re.M)
            self.check(1, len(states) >= 2 and all(s == "Full" for s in states),
                       f"{node}: OSPF neighbors {len(states)}, all Full", out)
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
        print("\nTask 3: all-active multihoming")
        self.lab.prefetch([(n, "show configuration interfaces ae0 | display set") for n in PES]
                          + [(n, "show lacp interfaces ae0") for n in list(PES) + list(UNTAGGED)])
        for node in SITE:
            cfg = self.config(node, "interfaces ae0")
            esi = self.esi(node)
            self.check(3, esi and esi != NULL_ESI, f"{node}: ae0 ESI {esi or 'none'}", cfg)
            self.check(3, "esi all-active" in cfg, f"{node}: ae0 esi all-active", cfg)
            self.check(3, self.sysid(node), f"{node}: LACP system-id {self.sysid(node) or 'none'}", cfg)
            lacp = self.lab.run(node, "show lacp interfaces ae0")
            ok = re.search(r"ge-0/0/5\s+Current.*Collecting distributing", lacp)
            if ok:
                why = ""
            elif "device ae0 not found" in lacp:
                why = " (device ae0 not found: is chassis aggregated-devices ethernet device-count set?)"
            elif "not found" in lacp or not lacp.strip():
                why = " (no LACP on ae0)"
            else:
                m = re.search(r"ge-0/0/5\s+(\S+)\s+\S+\s+\S+\s+(\S+(?: \S+)?)\s*$", lacp, re.M)
                why = f" (receive state {m.group(1)}, mux state {m.group(2)})" if m else ""
            self.check(3, ok, f"{node}: ge-0/0/5 collecting distributing{why}", lacp)
        for site, (a, b) in SITE_PES.items():
            self.check(3, self.esi(a) and self.esi(a) == self.esi(b), f"site {site}: {a} and {b} use the same ESI")
            self.check(3, self.sysid(a) and self.sysid(a) == self.sysid(b),
                       f"site {site}: {a} and {b} use the same LACP system-id")
        self.check(3, self.esi("vr1") != self.esi("vr2"), "site 1 and site 2 use different ESIs")
        for ce in UNTAGGED:
            lacp = self.lab.run(ce, "show lacp interfaces ae0")
            up = set(re.findall(r"(ge-0/0/[56])\s+Current.*Collecting distributing", lacp))
            parts = [f"{p} to {pe} " + ("up" if p in up else "not collecting") for p, pe in UPLINK_PE[ce].items()]
            self.check(3, len(up) == 2, f"{ce}: both uplinks in ae0 ({'; '.join(parts)})", lacp)

    # ---- Task 4 ---------------------------------------------------------------------------
    def task4(self):
        print(f"\nTask 4: port-based instance {INSTANCE}")
        self.lab.prefetch([(n, f"show configuration routing-instances {INSTANCE} | display set") for n in PES])
        for node, lo in PES.items():
            cfg = self.config(node, f"routing-instances {INSTANCE}")
            ifl = re.search(rf"{INSTANCE} interface (ae0\.\d+)", cfg)
            # any active vlan-id, including "vlan-id none", turns the instance into a VLAN-based service
            vlan_id = (re.search(rf"^set routing-instances {INSTANCE} vlan-id ", cfg, re.M)
                       and not re.search(rf"^deactivate routing-instances {INSTANCE} vlan-id", cfg, re.M))
            checks = {
                "instance-type evpn": "instance-type evpn" in cfg,
                "interface ae0.<unit>": ifl,
                f"RD {lo}:{RD_SUFFIX}": f"route-distinguisher {lo}:{RD_SUFFIX}" in cfg,
                TARGET: f"vrf-target {TARGET}" in cfg,
                "no instance vlan-id (not even none)": not vlan_id,
            }
            bad = [k for k, v in checks.items() if not v]
            self.check(4, not bad, f"{node}: {INSTANCE} " + ("ok" if not bad else "missing " + ", ".join(bad)), cfg)
            ae = self.config(node, "interfaces ae0")
            self.check(4, "encapsulation ethernet-bridge" in ae and not re.search(r"ae0 unit \d+ vlan-id", ae),
                       f"{node}: whole port attached (ae0 encapsulation ethernet-bridge, no VLAN units)", ae)
        rr = self.lab.run("vrr", "show route table bgp.evpn.0 match-prefix 3:*")
        for node, lo in PES.items():
            im = re.findall(rf"^3:{re.escape(lo)}:{RD_SUFFIX}::(\d+)::", rr, re.M)
            self.check(4, im == ["0"], f"vrr: one Type 3 route from {node} with Ethernet tag 0 (tags {im or 'none'})", rr)
        for ce, addr in UNTAGGED.items():
            dest = [a for c, a in UNTAGGED.items() if c != ce][0]
            ok, out = self.lab.ping(ce, dest)
            self.check(4, ok, f"{ce}: ping {dest} (untagged)", out)

    # ---- Task 5 ---------------------------------------------------------------------------
    def task5(self):
        print("\nTask 5: tag transparency")
        for vlan, addrs in TAGGED.items():
            for ce in addrs:
                dest = [a for c, a in addrs.items() if c != ce][0]
                ok, out = self.lab.ping(ce, dest)
                self.check(5, ok, f"{ce}: ping {dest} in VLAN {vlan}", out)
        rr = self.lab.run("vrr", "show route table bgp.evpn.0 match-prefix 2:*", cache=False)
        for vlan, addrs in TAGGED.items():
            for ce, addr in addrs.items():
                site = 1 if ce == SITE_CE[1] else 2
                hits = re.findall(rf"^2:(172\.16\.0\.\d+):{RD_SUFFIX}::0::[0-9a-f:]+::{re.escape(addr)}/304", rr, re.M)
                pes = [h for h in hits if h in (PES[n] for n in SITE_PES[site])]
                self.check(5, pes, f"vrr: VLAN {vlan} address {addr} in a Type 2 route with tag 0 from site {site}"
                           + (f" ({', '.join(pes)})" if pes else ""), rr)

    # ---- Task 6 ---------------------------------------------------------------------------
    def task6(self):
        print("\nTask 6: EVPN state (explanations not graded)")
        for ce, addr in UNTAGGED.items():  # fresh traffic so the MACs are in the EVPN database
            self.lab.ping(ce, [a for c, a in UNTAGGED.items() if c != ce][0])
        for site, pes in SITE_PES.items():
            dfs = {}
            for node in pes:
                out = self.lab.run(node, f"show evpn instance {INSTANCE} extensive")
                esi = self.esi(node) or NULL_ESI
                m = re.search(rf"ESI: {esi}.*?Designated forwarder: ([\d.]+)", out, re.S)
                dfs[node] = m.group(1) if m else None
            agreed = len(set(dfs.values())) == 1 and dfs[pes[0]] in (PES[pes[0]], PES[pes[1]])
            self.check(6, agreed, f"site {site}: {pes[0]} and {pes[1]} agree on the DF "
                       f"({', '.join(f'{n} {d}' for n, d in dfs.items())})")
        for node, site in (("vr1", 2), ("vr2", 1)):
            db = self.lab.run(node, f"show evpn database instance {INSTANCE}", cache=False)
            ce = SITE_CE[site]
            mac, esi = self.ce_mac(ce), self.esi(SITE_PES[site][0]) or NULL_ESI
            self.check(6, mac and re.search(rf"{mac}\s+{esi}", db), f"{node}: {ce} learned from ESI {esi}", db)
        routes = self.lab.run("vr1", "show route table bgp.evpn.0")
        types = sorted(set(re.findall(r"^([1-5]):", routes, re.M)))
        self.check(6, {"1", "2", "3", "4"} <= set(types), f"vr1: EVPN route types present {', '.join(types)}", routes)
        out = self.lab.run("vr1", f"show evpn instance {INSTANCE} extensive")
        m = re.search(r"Number of bridge domains: (\d+)", out)
        self.check(6, m and m.group(1) == "1", f"vr1: {INSTANCE} has one bridge domain ({m.group(1) if m else 'none'})", out)

    # ---- Task 7 ---------------------------------------------------------------------------
    def task7(self):
        print("\nTask 7: designated forwarder (link failure not graded)")
        self.lab.prefetch([(n, "show configuration interfaces ae0 | display set") for n in PES]
                          + [(n, f"show evpn instance {INSTANCE} extensive") for n in PES])
        prefs = {}
        for node in PES:
            cfg = self.config(node, "interfaces ae0")
            m = (None if re.search(r"^deactivate interfaces ae0 esi df-election-type", cfg, re.M)
                 else re.search(r"^set interfaces ae0 esi df-election-type preference value (\d+)", cfg, re.M))
            prefs[node] = int(m.group(1)) if m else None
            self.check(7, m, f"{node}: ae0 esi df-election-type preference value {prefs[node] or 'not set'}", cfg)
        for site, pes in SITE_PES.items():
            df, bk = DF[site], BACKUP[site]
            self.check(7, prefs[df] is not None and prefs[bk] is not None and prefs[df] > prefs[bk],
                       f"site {site}: {df} preference higher than {bk} "
                       f"({prefs[df] if prefs[df] is not None else 'not set'} vs "
                       f"{prefs[bk] if prefs[bk] is not None else 'not set'})")
            for node in pes:
                out = self.lab.run(node, f"show evpn instance {INSTANCE} extensive")
                esi = self.esi(node) or NULL_ESI
                seg = re.search(rf"ESI: {esi}(.*?)(?=\n\s*ESI: |\Z)", out, re.S)
                seg = seg.group(1) if seg else ""
                algo = re.search(r"DF Election Algorithm: (.*)", seg)
                got_df = re.search(r"Designated forwarder: ([\d.]+)", seg)
                got_bk = re.search(r"Backup forwarder: ([\d.]+)", seg)
                algo = algo.group(1).strip() if algo else "none"
                self.check(7, "pref" in algo.lower(), f"{node}: site {site} DF election algorithm {algo}", out)
                got = got_df.group(1) if got_df else "none"
                self.check(7, got == PES[df], f"{node}: site {site} DF is {got} (expected {df} {PES[df]})", out)
                got = got_bk.group(1) if got_bk else "none"
                self.check(7, got == PES[bk], f"{node}: site {site} backup forwarder is {got} "
                                              f"(expected {bk} {PES[bk]})", out)
        for ce, addr in UNTAGGED.items():
            dest = [a for c, a in UNTAGGED.items() if c != ce][0]
            ok, out = self.lab.ping(ce, dest)
            self.check(7, ok, f"{ce}: ping {dest} (untagged)", out)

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
    ap = argparse.ArgumentParser(description="Grade the 66-evpn-vlan-bundle lab")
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
