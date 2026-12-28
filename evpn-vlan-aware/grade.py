#!/usr/bin/env python3
"""Grade the evpn-vlan-aware lab.

Run on the netlab host, where the lab containers resolve as clab-ml-<id>-<node>:

    python3 grade.py --id 67            # Tasks 1-6 and 8
    python3 grade.py --id 67 --task 3 5 # selected tasks
    python3 grade.py --id 67 -v         # show the output behind failed checks

The script only runs operational commands (show, ping). It needs sshpass.
Values the readme leaves open (ESIs, LACP system IDs, LAG and bridge-domain names) are read from the
devices and checked for consistency, not compared with answer.md.
Task 7 (failover) and the explanations asked for in Tasks 5 and 6 are not graded. Task 8 (VXLAN) is
optional: leave it out with --task 1 2 3 4 5 6.
"""
import argparse
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

PES = {"vr1": "172.16.0.1", "vr2": "172.16.0.2", "vr7": "172.16.0.7", "vr8": "172.16.0.8"}
RR = "172.16.0.10"
NULL_ESI = "00:00:00:00:00:00:00:00:00:00"
INSTANCE, RD_SUFFIX, TARGET = "C10-vs", 1000, "target:65000:1000"
VLANS = (1001, 1002)
# Ethernet segments: name -> (CE, VLANs, [(PE, member port)])
SEGMENTS = {
    "site 1": ("vce10-1", (1001, 1002), [("vr1", "ge-0/0/5"), ("vr8", "ge-0/0/5")]),
    "site 2 VLAN 1001": ("vce10-2a", (1001,), [("vr2", "ge-0/0/5"), ("vr7", "ge-0/0/5")]),
    "site 2 VLAN 1002": ("vce10-2b", (1002,), [("vr2", "ge-0/0/6"), ("vr7", "ge-0/0/6")]),
}
CE_ADDR = {"vce10-1": {1001: "10.10.1.1", 1002: "10.10.2.1"}, "vce10-2a": {1001: "10.10.1.2"},
           "vce10-2b": {1002: "10.10.2.2"}}
NATIVE = {"site 1": 1001}  # vce10-1 sends VLAN 1001 untagged, VLAN 1002 tagged
CE_LOOPBACK = {"vce10-1": "10.10.255.1", "vce10-2a": "10.10.255.2"}  # routed over VLAN 1001
VX = {"instance": "C12-vxlan", "rd": 1200, "target": "target:65000:1200", "vni": "11200",
      "pes": {"vr1": "ge-0/0/6", "vr2": "ge-0/0/7"}, "ces": {"vce12-1": "10.12.0.1", "vce12-2": "10.12.0.2"}}
TASKS = [1, 2, 3, 4, 5, 6, 8]  # Task 7 (failover) is not graded


def vlan_set(text):
    """VLAN IDs in 'set ... 1001-1002' / '[ 1001 1002 ]' style values."""
    out = set()
    for tok in re.findall(r"\d+(?:-\d+)?", text):
        a, _, b = tok.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return out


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

    def ping(self, node, dest, instance=None, count=3, source=None):
        cmd = (f"ping {dest} count {count} rapid" + (f" routing-instance {instance}" if instance else "")
               + (f" source {source}" if source else ""))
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

    def lag_of(self, node, port):
        m = re.search(rf"interfaces {re.escape(port)} gigether-options 802\.3ad (ae\d+)", self.config(node, "interfaces"))
        return m.group(1) if m else None

    def esi(self, node, ae):
        m = re.search(r" esi ((?:[0-9a-f]{2}:){9}[0-9a-f]{2})\b", self.config(node, f"interfaces {ae}"), re.I) if ae else None
        return m.group(1).lower() if m else None

    def sysid(self, node, ae):
        m = re.search(r"lacp system-id (\S+)", self.config(node, f"interfaces {ae}")) if ae else None
        return m.group(1).lower() if m else None

    def ce_mac(self, ce, ifd="ae0"):
        out = self.lab.run(ce, f"show interfaces {ifd} | match \"Current address\"")
        m = re.search(r"Current address: ((?:[0-9a-f]{2}:){5}[0-9a-f]{2})", out, re.I)
        return m.group(1).lower() if m else None

    def ping_all(self, task):
        for ce, addrs in CE_ADDR.items():
            for vlan, addr in addrs.items():
                for peer, paddrs in CE_ADDR.items():
                    if peer != ce and vlan in paddrs:
                        ok, out = self.lab.ping(ce, paddrs[vlan])
                        self.check(task, ok, f"{ce}: ping {paddrs[vlan]} in VLAN {vlan}", out)
        for ce, lo in CE_LOOPBACK.items():
            peer = [a for c, a in CE_LOOPBACK.items() if c != ce][0]
            ok, out = self.lab.ping(ce, peer, source=lo)
            self.check(task, ok, f"{ce}: ping loopback {peer} from {lo} (untagged at both sites)", out)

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
        print("\nTask 3: all-active multihoming, three Ethernet segments")
        self.lab.prefetch([(n, "show configuration interfaces | display set") for n in PES]
                          + [(ce, "show lacp interfaces ae0") for ce in CE_ADDR])
        esis = {}
        for name, (ce, _, members) in SEGMENTS.items():
            seg_esi, seg_id = [], []
            for node, port in members:
                ae = self.lag_of(node, port)
                cfg = self.config(node, f"interfaces {ae}") if ae else ""
                esi, sysid = self.esi(node, ae), self.sysid(node, ae)
                seg_esi.append(esi)
                seg_id.append(sysid)
                self.check(3, ae, f"{node}: {port} is a member of {ae or 'no LAG'}")
                self.check(3, esi and esi != NULL_ESI and "esi all-active" in cfg,
                           f"{node}: {ae} all-active ESI {esi or 'none'}", cfg)
                self.check(3, sysid, f"{node}: {ae} LACP system-id {sysid or 'none'}", cfg)
                lacp = self.lab.run(node, f"show lacp interfaces {ae}") if ae else ""
                self.check(3, re.search(rf"{re.escape(port)}\s+Current.*Collecting distributing", lacp),
                           f"{node}: {port} collecting distributing", lacp)
            self.check(3, seg_esi[0] and len(set(seg_esi)) == 1, f"{name}: both PEs use the same ESI")
            self.check(3, seg_id[0] and len(set(seg_id)) == 1, f"{name}: both PEs use the same LACP system-id")
            esis[name] = seg_esi[0]
            lacp = self.lab.run(ce, "show lacp interfaces ae0")
            up = sorted(set(re.findall(r"(ge-0/0/[56])\s+Current.*Collecting distributing", lacp)))
            self.check(3, len(up) == 2, f"{ce}: both uplinks in ae0 ({', '.join(up) or 'none'})", lacp)
        self.check(3, None not in esis.values() and len(set(esis.values())) == 3, "the three segments use different ESIs")

    # ---- Task 4 ---------------------------------------------------------------------------
    def task4(self):
        print(f"\nTask 4: VLAN-aware instance {INSTANCE}")
        self.lab.prefetch([(n, f"show configuration routing-instances {INSTANCE} | display set") for n in PES])
        for node, lo in PES.items():
            cfg = self.config(node, f"routing-instances {INSTANCE}")
            bds = vlan_set(" ".join(re.findall(rf"{INSTANCE} bridge-domains \S+ vlan-id (\d+)", cfg)))
            ext = vlan_set(" ".join(re.findall(r"extended-vlan-list (.+)", cfg)))
            checks = {
                "instance-type virtual-switch": "instance-type virtual-switch" in cfg,
                f"RD {lo}:{RD_SUFFIX}": f"route-distinguisher {lo}:{RD_SUFFIX}" in cfg,
                TARGET: f"vrf-target {TARGET}" in cfg,
                "bridge domains 1001 and 1002": set(VLANS) <= bds,
                "extended-vlan-list 1001 and 1002": set(VLANS) <= ext,
            }
            bad = [k for k, v in checks.items() if not v]
            self.check(4, not bad, f"{node}: {INSTANCE} " + ("ok" if not bad else "missing " + ", ".join(bad)), cfg)
        for name, (ce, vlans, members) in SEGMENTS.items():
            for node, port in members:
                ae = self.lag_of(node, port)
                cfg = self.config(node, f"interfaces {ae}") if ae else ""
                inst = self.config(node, f"routing-instances {INSTANCE}")
                got = vlan_set(" ".join(re.findall(r"family bridge vlan-id(?:-list)? (.+)", cfg)))
                ok = ae and set(vlans) == got and re.search(rf"{INSTANCE} interface {ae}\.\d+", inst)
                self.check(4, ok, f"{node}: {ae} carries VLAN {', '.join(map(str, sorted(got))) or 'none'} in {INSTANCE}"
                           f" (expected {', '.join(map(str, vlans))})", cfg)
                if name in NATIVE:
                    native = (None if re.search(rf"^deactivate interfaces {ae} native-vlan-id", cfg, re.M)
                              else re.search(rf"^set interfaces {ae} native-vlan-id (\d+)", cfg, re.M))
                    self.check(4, native and int(native.group(1)) == NATIVE[name],
                               f"{node}: {ae} puts untagged frames in VLAN {NATIVE[name]}"
                               f" (native-vlan-id {native.group(1) if native else 'none'})", cfg)
        rr = self.lab.run("vrr", "show route table bgp.evpn.0 match-prefix 3:*")
        for node, lo in PES.items():
            tags = sorted(set(re.findall(rf"^3:{re.escape(lo)}:{RD_SUFFIX}::(\d+)::", rr, re.M)))
            self.check(4, tags == [str(v) for v in VLANS], f"vrr: Type 3 routes from {node} for tags {', '.join(tags) or 'none'}", rr)
        self.ping_all(4)

    # ---- Task 5 ---------------------------------------------------------------------------
    def task5(self):
        print("\nTask 5: tagged and untagged sites")
        self.ping_all(5)
        rr = self.lab.run("vrr", "show route table bgp.evpn.0 match-prefix 2:*", cache=False)
        for ce, vlan in (("vce10-2a", 1001), ("vce10-2b", 1002)):
            mac = self.ce_mac(ce)
            hits = re.findall(rf"^2:(172\.16\.0\.\d+):{RD_SUFFIX}::(\d+)::{mac}", rr, re.M) if mac else []
            tags = sorted({t for _, t in hits})
            self.check(5, tags == [str(vlan)], f"vrr: untagged {ce} advertised with Ethernet tag {', '.join(tags) or 'none'}"
                       f" (expected {vlan})", rr)
        db = self.lab.run("vr1", f"show evpn database instance {INSTANCE}", cache=False)
        for ce, vlan in (("vce10-2a", 1001), ("vce10-2b", 1002)):
            mac = self.ce_mac(ce)
            seen = sorted(set(re.findall(rf"^(\d+)\s+{mac}\s", db, re.M))) if mac else []
            self.check(5, seen == [str(vlan)], f"vr1: {ce} in the EVPN database for VLAN {', '.join(seen) or 'none'}"
                       f" only (expected {vlan})", db)

    # ---- Task 6 ---------------------------------------------------------------------------
    def task6(self):
        print("\nTask 6: EVPN state (explanations not graded)")
        self.ping_all(6)
        out = {n: self.lab.run(n, f"show evpn instance {INSTANCE} extensive", cache=False) for n in PES}
        for name, (ce, _, members) in SEGMENTS.items():
            dfs = {}
            for node, port in members:
                esi = self.esi(node, self.lag_of(node, port)) or NULL_ESI
                m = re.search(rf"ESI: {esi}.*?Designated forwarder: ([\d.]+)", out[node], re.S)
                dfs[node] = m.group(1) if m else None
            pes = [PES[n] for n, _ in members]
            self.check(6, len(set(dfs.values())) == 1 and list(dfs.values())[0] in pes,
                       f"{name}: both PEs agree on the DF ({', '.join(f'{n} {d}' for n, d in dfs.items())})")
        db = self.lab.run("vr1", f"show evpn database instance {INSTANCE}", cache=False)
        for name in ("site 2 VLAN 1001", "site 2 VLAN 1002"):
            ce, vlans, members = SEGMENTS[name]
            mac, esi = self.ce_mac(ce), self.esi(members[0][0], self.lag_of(*members[0])) or NULL_ESI
            self.check(6, mac and re.search(rf"^{vlans[0]}\s+{mac}\s+{esi}", db, re.M),
                       f"vr1: {ce} learned in VLAN {vlans[0]} from ESI {esi}", db)
        routes = self.lab.run("vr1", "show route table bgp.evpn.0")
        types = sorted(set(re.findall(r"^([1-5]):", routes, re.M)))
        self.check(6, {"1", "2", "3", "4"} <= set(types), f"vr1: EVPN route types present {', '.join(types)}", routes)
        m = re.search(r"Number of bridge domains: (\d+)", out["vr1"])
        self.check(6, m and m.group(1) == "2", f"vr1: {INSTANCE} has two bridge domains ({m.group(1) if m else 'none'})", out["vr1"])

    # ---- Task 8 ---------------------------------------------------------------------------
    def task8(self):
        print("\nTask 8: optional, EVPN-VXLAN for C12")
        name = VX["instance"]
        for node, port in VX["pes"].items():
            cfg = self.config(node, f"routing-instances {name}")
            checks = {
                "instance-type virtual-switch": "instance-type virtual-switch" in cfg,
                "vtep-source-interface lo0.0": "vtep-source-interface lo0.0" in cfg,
                f"interface {port}.<unit>": re.search(rf"{name} interface {re.escape(port)}\.\d+", cfg),
                f"RD {PES[node]}:{VX['rd']}": f"route-distinguisher {PES[node]}:{VX['rd']}" in cfg,
                VX["target"]: f"vrf-target {VX['target']}" in cfg,
                "encapsulation vxlan": "protocols evpn encapsulation vxlan" in cfg,
                f"vni {VX['vni']}": f"vxlan vni {VX['vni']}" in cfg,
            }
            bad = [k for k, v in checks.items() if not v]
            self.check(8, not bad, f"{node}: {name} " + ("ok" if not bad else "missing " + ", ".join(bad)), cfg)
        for node in VX["pes"]:
            peer = [PES[n] for n in VX["pes"] if n != node][0]
            out = self.lab.run(node, "show l2-learning vxlan-tunnel-end-point remote")
            self.check(8, re.search(rf"^\s*{re.escape(peer)}\s+{name}", out, re.M),
                       f"{node}: remote VTEP {peer} in {name}", out)
        rr = self.lab.run("vrr", f"show route table bgp.evpn.0 match-prefix 3:*:{VX['rd']}* extensive")
        for node in VX["pes"]:
            lo = PES[node]
            blk = rr.split(f"3:{lo}:{VX['rd']}::")[1].split("\n3:")[0] if f"3:{lo}:{VX['rd']}::" in rr else ""
            ok = blk.startswith(f"{VX['vni']}::") and "encapsulation:vxlan" in blk
            self.check(8, ok, f"vrr: Type 3 route from {node} with VNI {VX['vni']} and encapsulation vxlan", rr)
        a, b = VX["ces"].items()
        for (ce, _), (_, dest) in ((a, b), (b, a)):
            ok, out = self.lab.ping(ce, dest)
            self.check(8, ok, f"{ce}: ping {dest}", out)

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
    ap = argparse.ArgumentParser(description="Grade the evpn-vlan-aware lab")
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
