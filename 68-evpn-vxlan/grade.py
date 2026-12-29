#!/usr/bin/env python3
"""Grade the 68-evpn-vxlan lab.

Run on the netlab host, where the lab containers resolve as clab-ml-<id>-<node>:

    python3 grade.py --id 68            # all tasks
    python3 grade.py --id 68 --task 3 4 # selected tasks
    python3 grade.py --id 68 -v         # show the output behind failed checks

The script only runs operational commands (show, ping). It needs sshpass.
Nothing is compared with MAC addresses; the bridge-domain name and the access unit are read from the
devices. The explanations asked for in Task 4 are not graded.
"""
import argparse
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

PES = {"vr1": "172.16.0.1", "vr2": "172.16.0.2"}
RR = "172.16.0.10"
INSTANCE, VLAN, VNI, RD_SUFFIX, TARGET = "C12-vxlan", "1200", "11200", "1200", "target:65000:1200"
PE_PORT = "ge-0/0/5"
CES = {"vce12-1": "10.12.0.1", "vce12-2": "10.12.0.2"}
CE_LOOPBACK = {"vce12-1": "10.12.255.1", "vce12-2": "10.12.255.2"}
MAX_DF_PING = 1422  # 1500 core IP MTU - 20 IP - 8 UDP - 8 VXLAN - 14 inner Ethernet - 20 IP - 8 ICMP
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

    def ping(self, node, dest, source=None, count=3, size=None):
        cmd = (f"ping {dest} count {count} rapid" + (f" source {source}" if source else "")
               + (f" size {size} do-not-fragment" if size else ""))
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

    def other(self, node):
        return next(n for n in PES if n != node)

    # ---- Task 1 ---------------------------------------------------------------------------
    def task1(self):
        print("\nTask 1: OSPF underlay")
        nodes = list(PES) + ["vrr"]
        self.lab.prefetch([(n, "show ospf neighbor") for n in nodes]
                          + [(n, f"show route {PES[self.other(n)]} exact") for n in PES])
        for node in nodes:
            out = self.lab.run(node, "show ospf neighbor")
            states = re.findall(r"^\d+\.\d+\.\d+\.\d+\s+\S+\s+(\S+)", out, re.M)
            want = 2 if node == "vrr" else 1
            self.check(1, len(states) == want and all(s == "Full" for s in states),
                       f"{node}: {len(states)} OSPF neighbors (expected {want}), all Full", out)
        for node in PES:
            lo = PES[self.other(node)]
            out = self.lab.run(node, f"show route {lo} exact")
            self.check(1, re.search(rf"^{re.escape(lo)}/32\s+\*\[OSPF/", out, re.M),
                       f"{node}: OSPF route to {lo}/32", out)

    # ---- Task 2 ---------------------------------------------------------------------------
    def task2(self):
        print("\nTask 2: BGP EVPN signaling")
        pairs = [(n, RR) for n in PES] + [("vrr", lo) for lo in PES.values()]
        self.lab.prefetch([(n, f"show bgp neighbor {p}") for n, p in pairs])
        for node, peer in pairs:
            out = self.lab.run(node, f"show bgp neighbor {peer}")
            m = re.search(r"NLRI for this session: (.*)", out)
            nlri = m.group(1).strip() if m else "session down"
            self.check(2, "evpn" in nlri and "inet-unicast" in nlri, f"{node}: NLRI to {peer} = {nlri}", out)

    # ---- Task 3 ---------------------------------------------------------------------------
    def task3(self):
        print(f"\nTask 3: VXLAN instance {INSTANCE}")
        self.lab.prefetch([(n, f"show configuration routing-instances {INSTANCE} | display set") for n in PES]
                          + [(n, f"show configuration interfaces {PE_PORT} | display set") for n in PES])
        for node, lo in PES.items():
            cfg = self.config(node, f"routing-instances {INSTANCE}")
            i = re.escape(INSTANCE)
            unit = re.search(rf"^set routing-instances {i} interface {re.escape(PE_PORT)}\.(\d+)$", cfg, re.M)
            checks = {
                "instance-type virtual-switch": active(cfg, rf"^set routing-instances {i} instance-type virtual-switch$"),
                "vtep-source-interface lo0.0": active(cfg, rf"^set routing-instances {i} vtep-source-interface lo0\.0$"),
                f"interface {PE_PORT}.<unit>": unit and active(cfg, re.escape(unit.group(0))),
                f"RD {lo}:{RD_SUFFIX}": active(cfg, rf" route-distinguisher {re.escape(lo)}:{RD_SUFFIX}$"),
                TARGET: active(cfg, rf" vrf-target {TARGET}$"),
                "evpn encapsulation vxlan": active(cfg, r" protocols evpn encapsulation vxlan$"),
                f"extended-vni-list {VNI}": active(cfg, rf" protocols evpn extended-vni-list {VNI}$"),
                f"bridge domain VLAN {VLAN} with VNI {VNI}": self.bd_ok(cfg),
            }
            bad = [k for k, v in checks.items() if not v]
            self.check(3, not bad, f"{node}: {INSTANCE} " + ("ok" if not bad else "missing " + ", ".join(bad)), cfg)
            port = self.config(node, f"interfaces {PE_PORT}")
            u = unit.group(1) if unit else r"\d+"
            ok = (active(port, rf"^set interfaces {re.escape(PE_PORT)} unit {u} family bridge interface-mode access$")
                  and active(port, rf"^set interfaces {re.escape(PE_PORT)} unit {u} family bridge vlan-id {VLAN}$"))
            self.check(3, ok, f"{node}: {PE_PORT} access port in VLAN {VLAN}", port)
        for ce, addr in CES.items():
            peer = next(c for c in CES if c != ce)
            ok, out = self.lab.ping(ce, CES[peer])
            self.check(3, ok, f"{ce}: ping {peer} {CES[peer]}", out)
            ok, out = self.lab.ping(ce, CE_LOOPBACK[peer], source=CE_LOOPBACK[ce])
            self.check(3, ok, f"{ce}: ping {peer} loopback {CE_LOOPBACK[peer]} source {CE_LOOPBACK[ce]}", out)

    def bd_ok(self, cfg):
        """One bridge domain has vlan-id VLAN and vxlan vni VNI, whatever its name."""
        i = re.escape(INSTANCE)
        for bd in set(re.findall(rf"^set routing-instances {i} bridge-domains (\S+) ", cfg, re.M)):
            b = re.escape(bd)
            if (active(cfg, rf"^set routing-instances {i} bridge-domains {b} vlan-id {VLAN}$")
                    and active(cfg, rf"^set routing-instances {i} bridge-domains {b} vxlan vni {VNI}$")):
                return True
        return False

    # ---- Task 4 ---------------------------------------------------------------------------
    def task4(self):
        print("\nTask 4: EVPN-VXLAN state (explanations not graded)")
        self.lab.prefetch([(n, "show l2-learning vxlan-tunnel-end-point remote") for n in PES])
        for node in PES:
            peer = PES[self.other(node)]
            out = self.lab.run(node, "show l2-learning vxlan-tunnel-end-point remote")
            self.check(4, re.search(rf"^\s*{re.escape(peer)}\s+{re.escape(INSTANCE)}", out, re.M),
                       f"{node}: remote VTEP {peer} in {INSTANCE}", out)
        rr = self.lab.run("vrr", "show route table bgp.evpn.0 match-prefix 3:* extensive")
        for node, lo in PES.items():
            key = f"3:{lo}:{RD_SUFFIX}::"
            blk = rr.split(key)[1].split("\n3:")[0] if key in rr else ""
            ok = blk.startswith(f"{VNI}::") and "encapsulation:vxlan" in blk
            self.check(4, ok, f"vrr: Type 3 route from {node} with VNI {VNI} as Ethernet tag and encapsulation vxlan", rr)
        # Largest unfragmented ping across the service: MAX_DF_PING passes, one byte more doesn't.
        src, dst = "vce12-1", CES["vce12-2"]
        ok, out = self.lab.ping(src, dst, size=MAX_DF_PING)
        self.check(4, ok, f"{src}: ping {dst} size {MAX_DF_PING} do-not-fragment succeeds", out)
        out = self.lab.run(src, f"ping {dst} count 3 rapid size {MAX_DF_PING + 1} do-not-fragment", cache=False)
        m = re.search(r"(\d+) packets transmitted, (\d+) packets received", out)
        self.check(4, m and m.group(1) != "0" and m.group(2) == "0",
                   f"{src}: ping {dst} size {MAX_DF_PING + 1} do-not-fragment is dropped", out)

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
    ap = argparse.ArgumentParser(description="Grade the 68-evpn-vxlan lab")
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
