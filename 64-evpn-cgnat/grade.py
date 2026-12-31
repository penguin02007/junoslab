#!/usr/bin/env python3
"""Grade the 64-evpn-cgnat lab.

Run on the netlab host, where the lab containers resolve as clab-ml-<id>-<node>:

    python3 grade.py --id 64            # all tasks
    python3 grade.py --id 64 --task 2 4 # selected tasks
    python3 grade.py --id 64 -v         # show the output behind failed checks

The script only runs operational commands (show, ping). It needs sshpass.
The explanations asked for in Tasks 1, 3 and 5 are not graded.
"""
import argparse
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

PES = {"vr1": "172.16.0.1", "vr2": "172.16.0.2", "vr7": "172.16.0.7", "vr8": "172.16.0.8"}
RR = "172.16.0.10"
CES = {"vce7-1": "10.7.0.1", "vce7-2": "10.7.0.2"}
GW = "10.7.0.254"
INTERNET, NAT_POOL = "192.0.2.1", "203.0.113.12"
TABLE_SIZE, MAC_AGE, LAG_MAC_LIMIT = 2000, 1800, 25  # C7-evpn
LAG_UNIT = {"vr1": "ae0.900", "vr8": "ae0.900", "vr2": "ae0.901", "vr7": "ae0.901"}
TASKS = [1, 2, 3, 4, 5]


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
        self.results = {}  # task -> list of ok

    def check(self, task, ok, text, evidence=""):
        self.results.setdefault(task, []).append(bool(ok))
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {text}")
        if not ok and self.lab.verbose and evidence:
            for line in evidence.strip().splitlines()[:15]:
                print(f"         | {line}")

    def config(self, node, path):
        return self.lab.run(node, f"show configuration {path} | display set")

    # ---- Task 1 ---------------------------------------------------------------------------
    def task1(self):
        print("\nTask 1: starting point (preconfigured)")
        self.lab.prefetch([(n, "show route table inet.3 protocol ldp terse") for n in PES]
                          + [(n, f"show bgp neighbor {RR}") for n in PES])
        for node in PES:
            out = self.lab.run(node, "show route table inet.3 protocol ldp terse")
            want = [lo for n, lo in PES.items() if n != node]
            missing = [lo for lo in want if f"{lo}/32" not in out]
            self.check(1, not missing, f"{node}: LDP /32 to {', '.join(want)}"
                       + (f" (missing {', '.join(missing)})" if missing else ""), out)
            out = self.lab.run(node, f"show bgp neighbor {RR}")
            m = re.search(r"NLRI for this session: (.*)", out)
            nlri = m.group(1).strip() if m else "session down"
            self.check(1, "evpn" in nlri and "inet-unicast" in nlri, f"{node}: NLRI to vRR = {nlri}", out)
        for ce in CES:
            for dest in [a for c, a in CES.items() if c != ce] + [GW]:
                ok, out = self.lab.ping(ce, dest)
                self.check(1, ok, f"{ce}: ping {dest}", out)

    # ---- Task 2 ---------------------------------------------------------------------------
    def task2(self):
        print("\nTask 2: Type 5 VRF C7-l3")
        self.lab.prefetch([(n, "show configuration routing-instances C7-l3 | display set") for n in PES])
        for node, lo in PES.items():
            cfg = self.lab.run(node, "show configuration routing-instances C7-l3 | display set")
            inst = "^set routing-instances C7-l3"
            checks = {
                "instance-type vrf": active(cfg, rf"{inst} instance-type vrf$"),
                "interface irb": active(cfg, rf"{inst} interface irb\.\d+$"),
                f"RD {lo}:701": active(cfg, rf"{inst} route-distinguisher {re.escape(lo)}:701$"),
                "target:65000:701": active(cfg, rf"{inst} vrf-target target:65000:701$"),
                "vrf-table-label": active(cfg, rf"{inst} vrf-table-label$"),
                "ip-prefix-routes": active(cfg, rf"{inst} protocols evpn ip-prefix-routes( |$)"),
            }
            bad = [k for k, v in checks.items() if not v]
            self.check(2, not bad, f"{node}: C7-l3 " + ("ok" if not bad else "missing " + ", ".join(bad)), cfg)

    # ---- Task 3 ---------------------------------------------------------------------------
    def task3(self):
        print("\nTask 3: VRF routes (explanations not graded)")
        for node in PES:
            out = self.lab.run(node, "show route table C7-l3.inet.0 10.7.0.0/24 exact")
            self.check(3, re.search(r"10\.7\.0\.0/24\s+\*\[Direct/", out), f"{node}: 10.7.0.0/24 Direct in C7-l3", out)
        rr = self.lab.run("vrr", "show route table bgp.evpn.0")
        for node, lo in PES.items():
            self.check(3, f"5:{lo}:701::0::10.7.0.0::24" in rr, f"vrr: Type 5 10.7.0.0/24 from {node}", rr)

    # ---- Task 4 ---------------------------------------------------------------------------
    def task4(self):
        print("\nTask 4: Internet through CGNAT")
        cfg = self.config("vr7", "routing-instances C7-l3")
        statics = re.findall(r"routing-options static route (\S+) next-hop (\S+)", cfg)
        statics = [r for r in statics if active(cfg, rf"static route {re.escape(r[0])} next-hop {re.escape(r[1])}$")]
        self.check(4, statics == [("0.0.0.0/0", "172.20.20.1")],
                   f"vr7: single static route in C7-l3 ({', '.join(' via '.join(r) for r in statics) or 'none'})", cfg)
        self.check(4, active(cfg, r"^set routing-instances C7-l3 interface ge-0/0/6\.0$"), "vr7: ge-0/0/6.0 in C7-l3", cfg)
        master = self.config("vr7", "routing-options static")
        self.check(4, not active(master, r" static route 0\.0\.0\.0/0 "), "vr7: no default route in the master instance", master)
        out = self.lab.run("vr7", "show route table C7-l3.inet.0 0.0.0.0/0 exact")
        self.check(4, re.search(r"0\.0\.0\.0/0\s+\*\[Static/.*?to 172\.20\.20\.1 via ge-0/0/6\.0", out, re.S),
                   "vr7: default route Static to 172.20.20.1", out)
        out = self.lab.run("vr7", "show route table C7-l3.inet.0 10.7.0.1/32 exact")
        self.check(4, re.search(r"10\.7\.0\.1/32\s+\*\[EVPN/170\]", out), "vr7: 10.7.0.1/32 as EVPN Type 5 from site 1", out)
        for node in ("vr1", "vr2", "vr8"):
            out = self.lab.run(node, "show route table C7-l3.inet.0 0.0.0.0/0 exact")
            self.check(4, re.search(r"0\.0\.0\.0/0\s+\*\[EVPN/", out), f"{node}: default route as EVPN Type 5", out)
        nat = self.lab.run("cgnat", "show security nat source summary")
        self.check(4, re.search(rf"{re.escape(NAT_POOL)}-{re.escape(NAT_POOL)}\s+\S+\s+yes", nat),
                   f"cgnat: source NAT pool {NAT_POOL}/32 with port translation", nat)
        for ce in CES:
            ok, out = self.lab.ping(ce, INTERNET, count=5)
            self.check(4, ok, f"{ce}: ping {INTERNET}", out)
        # translation: keep a ping running from vce7-1 while reading the flow table
        bg = threading.Thread(target=self.lab.run, args=("vce7-1", f"ping {INTERNET} count 30 interval 0.2"),
                              kwargs={"cache": False})
        bg.start()
        time.sleep(3)
        flows = self.lab.run("cgnat", f"show security flow session destination-prefix {INTERNET}", cache=False)
        bg.join()
        self.check(4, re.search(rf"In: 10\.7\.0\.1/\d+ --> {re.escape(INTERNET)}.*?Out: {re.escape(INTERNET)}/\d+ --> "
                                rf"{re.escape(NAT_POOL)}/\d+", flows, re.S),
                   f"cgnat: 10.7.0.1 translated to {NAT_POOL}", flows)

    # ---- Task 5 ---------------------------------------------------------------------------
    def task5(self):
        print("\nTask 5: MAC limits in C7-evpn (explanation not graded)")
        self.lab.prefetch([(n, "show configuration routing-instances C7-evpn | display set") for n in PES])
        evpn = r"^set routing-instances C7-evpn protocols evpn"
        for node, unit in LAG_UNIT.items():
            cfg = self.config(node, "routing-instances C7-evpn")
            limit = rf"{evpn} interface {re.escape(unit)} interface-mac-limit"
            self.check(5, active(cfg, rf"{evpn} mac-table-size {TABLE_SIZE}$")
                       and not active(cfg, rf"{evpn} mac-table-size (\d+ )?packet-action drop$"),
                       f"{node}: MAC table limited to {TABLE_SIZE} entries, new MACs still forwarded", cfg)
            self.check(5, active(cfg, rf"{limit} {LAG_MAC_LIMIT}( |$)"), f"{node}: {unit} limited to {LAG_MAC_LIMIT} MACs", cfg)
            self.check(5, active(cfg, rf"{limit} (\d+ )?packet-action drop$"), f"{node}: {unit} drops new MACs at the limit", cfg)
            self.check(5, active(cfg, rf"{evpn} mac-table-aging-time {MAC_AGE}$"),
                       f"{node}: MAC addresses age out after {MAC_AGE} seconds", cfg)
        for ce, addr in CES.items():
            for dest in [a for a in CES.values() if a != addr] + [INTERNET]:
                ok, out = self.lab.ping(ce, dest)
                self.check(5, ok, f"{ce}: ping {dest}", out)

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
    ap = argparse.ArgumentParser(description="Grade the 64-evpn-cgnat lab")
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
