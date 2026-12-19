#!/usr/bin/env python3
"""Grade lab against answer.md.

Run on the netlab host, where the lab containers resolve as clab-ml-<id>-<node>:

    python3 grade.py --id 64            # all tasks
    python3 grade.py --id 64 --task 3 7 # selected tasks
    python3 grade.py --id 64 -v         # show the output behind failed checks

The script only runs operational commands (show, ping). It needs sshpass.
Tasks 5 and parts of other tasks ask for explanations, which are not graded here.
"""
import argparse
import ipaddress
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

PES = {"vr1": "172.16.0.1", "vr2": "172.16.0.2", "vr7": "172.16.0.7", "vr8": "172.16.0.8"}
RR = "172.16.0.10"
# The readme leaves the ESI and LACP system ID values to the candidate, so the grader reads them
# from each PE and checks that they are consistent, not that they match answer.md.
SITE = {"vr1": (1, "ae0.900"), "vr8": (1, "ae0.900"), "vr2": (2, "ae0.901"), "vr7": (2, "ae0.901")}
SITE_PES = {1: ("vr1", "vr8"), 2: ("vr2", "vr7")}
SITE_CE = {1: "vce7-1", 2: "vce7-2"}
NULL_ESI = "00:00:00:00:00:00:00:00:00:00"
CES = {"vce7-1": "10.7.0.1", "vce7-2": "10.7.0.2"}
GW = "10.7.0.254"
INTERNET, NAT_POOL = "192.0.2.1", "203.0.113.12"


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
        out = self.run(node, cmd, cache=False)
        m = re.search(r"(\d+) packets transmitted, (\d+) packets received", out)
        return bool(m) and m.group(2) != "0" and m.group(1) == m.group(2) and "DUP!" not in out, out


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
        print("\nTask 3: all-active multihoming")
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

    # ---- Task 4 ---------------------------------------------------------------------------
    def task4(self):
        print("\nTask 4: EVPN instance C7-evpn and gateway")
        self.lab.prefetch([(n, "show configuration routing-instances C7-evpn | display set") for n in PES]
                          + [(n, "show configuration interfaces irb | display set") for n in PES])
        macs = {}
        for node, lo in PES.items():
            cfg = self.lab.run(node, "show configuration routing-instances C7-evpn | display set")
            unit = SITE[node][1]
            checks = {
                "instance-type evpn": "instance-type evpn" in cfg,
                f"interface {unit}": f"interface {unit}" in cfg,
                f"RD {lo}:700": f"route-distinguisher {lo}:700" in cfg,
                "target:65000:700": "vrf-target target:65000:700" in cfg,
                "routing-interface irb": "routing-interface irb." in cfg,
            }
            bad = [k for k, v in checks.items() if not v]
            self.check(4, not bad, f"{node}: C7-evpn " + ("ok" if not bad else "missing " + ", ".join(bad)), cfg)
            irb = self.lab.run(node, "show configuration interfaces irb | display set")
            addr = re.search(rf"family inet address ({re.escape(GW)}/\d+)", irb)
            self.check(4, addr and addr.group(1) == f"{GW}/24",
                       f"{node}: gateway {addr.group(1) if addr else 'none'} (expected {GW}/24)", irb)
            mac = re.search(r" mac ((?:[0-9a-f]{2}:){5}[0-9a-f]{2})", irb, re.I)
            macs[node] = mac.group(1).lower() if mac else None
            self.check(4, mac, f"{node}: gateway MAC set by hand ({macs[node] or 'none'})", irb)
        # The readme asks for the same MAC everywhere, not a specific value.
        found = ", ".join(f"{n} {m or 'none'}" for n, m in macs.items())
        self.check(4, None not in macs.values() and len(set(macs.values())) == 1,
                   f"all PEs use the same gateway MAC ({found})")
        for ce, addr in CES.items():
            for dest in [a for c, a in CES.items() if c != ce] + [GW]:
                ok, out = self.lab.ping(ce, dest)
                self.check(4, ok, f"{ce}: ping {dest}", out)

    # ---- Task 5 ---------------------------------------------------------------------------
    def task5(self):
        print("\nTask 5: EVPN state (explanations not graded)")
        # Default (MOD based) DF election: order the site's PEs by address, DF = list[VLAN mod 2].
        for site, pes in SITE_PES.items():
            ordered = sorted((PES[n] for n in pes), key=ipaddress.ip_address)
            for node in pes:
                out = self.lab.run(node, "show evpn instance C7-evpn extensive")
                esi = self.esi(node) or NULL_ESI
                vlan = re.search(r"VLAN ID: (\d+)", out)
                want = ordered[int(vlan.group(1)) % len(ordered)] if vlan else "?"
                m = re.search(rf"ESI: {esi}.*?Designated forwarder: (\S+)", out, re.S)
                df = m.group(1) if m else "none"
                self.check(5, df == want, f"{node}: site {site} DF is {df} (expected {want})", out)
        db = self.lab.run("vr1", "show evpn database instance C7-evpn")
        for site, ce in SITE_CE.items():
            addr, esi = CES[ce], self.esi(SITE_PES[site][0]) or NULL_ESI
            ok = re.search(rf"{esi}\s+.*{re.escape(addr)}\b", db)
            self.check(5, ok, f"vr1: {ce} ({addr}) learned from ESI {esi}", db)
        routes = self.lab.run("vr1", "show route table bgp.evpn.0")
        types = sorted(set(re.findall(r"^([1-5]):", routes, re.M)))
        self.check(5, {"1", "2", "3", "4"} <= set(types), f"vr1: EVPN route types present {', '.join(types)}", routes)

    # ---- Task 6 ---------------------------------------------------------------------------
    def task6(self):
        print("\nTask 6: Type 5 VRF C7-l3")
        self.lab.prefetch([(n, "show configuration routing-instances C7-l3 | display set") for n in PES])
        for node, lo in PES.items():
            cfg = self.lab.run(node, "show configuration routing-instances C7-l3 | display set")
            checks = {
                "instance-type vrf": "instance-type vrf" in cfg,
                "interface irb": "interface irb." in cfg,
                f"RD {lo}:701": f"route-distinguisher {lo}:701" in cfg,
                "target:65000:701": "vrf-target target:65000:701" in cfg,
                "vrf-table-label": "vrf-table-label" in cfg,
                "ip-prefix-routes": "protocols evpn ip-prefix-routes" in cfg,
            }
            bad = [k for k, v in checks.items() if not v]
            self.check(6, not bad, f"{node}: C7-l3 " + ("ok" if not bad else "missing " + ", ".join(bad)), cfg)
        rr = self.lab.run("vrr", "show route table bgp.evpn.0")
        for node, lo in PES.items():
            self.check(6, f"5:{lo}:701::0::10.7.0.0::24" in rr, f"vrr: Type 5 10.7.0.0/24 from {node}", rr)

    # ---- Task 7 ---------------------------------------------------------------------------
    def task7(self):
        print("\nTask 7: Internet through CGNAT")
        cfg = self.config("vr7", "routing-instances C7-l3")
        statics = re.findall(r"routing-options static route (\S+) next-hop (\S+)", cfg)
        self.check(7, statics == [("0.0.0.0/0", "172.20.20.1")],
                   f"vr7: single static route in C7-l3 ({', '.join(' via '.join(r) for r in statics) or 'none'})", cfg)
        self.check(7, "interface ge-0/0/6.0" in cfg, "vr7: ge-0/0/6.0 in C7-l3", cfg)
        master = self.config("vr7", "routing-options static")
        self.check(7, "0.0.0.0/0" not in master, "vr7: no default route in the master instance", master)
        out = self.lab.run("vr7", "show route table C7-l3.inet.0 0.0.0.0/0 exact")
        self.check(7, re.search(r"0\.0\.0\.0/0\s+\*\[Static/.*?to 172\.20\.20\.1 via ge-0/0/6\.0", out, re.S),
                   "vr7: default route Static to 172.20.20.1", out)
        for node in ("vr1", "vr2", "vr8"):
            out = self.lab.run(node, "show route table C7-l3.inet.0 0.0.0.0/0 exact")
            self.check(7, re.search(r"0\.0\.0\.0/0\s+\*\[EVPN/", out), f"{node}: default route as EVPN Type 5", out)
        nat = self.lab.run("cgnat", "show security nat source summary")
        self.check(7, re.search(rf"{re.escape(NAT_POOL)}-{re.escape(NAT_POOL)}\s+\S+\s+yes", nat),
                   f"cgnat: source NAT pool {NAT_POOL}/32 with port translation", nat)
        for ce in CES:
            ok, out = self.lab.ping(ce, INTERNET, count=5)
            self.check(7, ok, f"{ce}: ping {INTERNET}", out)
        # translation: keep a ping running from vce7-1 while reading the flow table
        bg = threading.Thread(target=self.lab.run, args=("vce7-1", f"ping {INTERNET} count 30 interval 0.2"),
                              kwargs={"cache": False})
        bg.start()
        time.sleep(3)
        flows = self.lab.run("cgnat", f"show security flow session destination-prefix {INTERNET}", cache=False)
        bg.join()
        self.check(7, re.search(rf"In: 10\.7\.0\.1/\d+ --> {re.escape(INTERNET)}.*?Out: {re.escape(INTERNET)}/\d+ --> "
                                rf"{re.escape(NAT_POOL)}/\d+", flows, re.S),
                   f"cgnat: 10.7.0.1 translated to {NAT_POOL}", flows)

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
    ap = argparse.ArgumentParser(description="Grade the evpn-cgnat lab against answer.md")
    ap.add_argument("--id", required=True, help="netlab multilab ID (containers are clab-ml-<id>-<node>)")
    ap.add_argument("--task", type=int, nargs="*", choices=range(1, 8), help="tasks to grade (default: all)")
    ap.add_argument("--user", default="admin")
    ap.add_argument("--password", default="admin@123")
    ap.add_argument("-v", "--verbose", action="store_true", help="show device output for failed checks")
    args = ap.parse_args()

    grader = Grader(Lab(args.id, args.user, args.password, args.verbose))
    for task in args.task or range(1, 8):
        getattr(grader, f"task{task}")()
    sys.exit(0 if grader.summary() else 1)


if __name__ == "__main__":
    main()
