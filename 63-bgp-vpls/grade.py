#!/usr/bin/env python3
"""Grade the 63-bgp-vpls lab.

Run on the netlab host, where the lab containers resolve as clab-ml-<id>-<node>:

    python3 grade.py --id 63            # all tasks
    python3 grade.py --id 63 --task 4 5 # selected tasks
    python3 grade.py --id 63 -v         # show the output behind failed checks

The script only runs operational commands (show, ping). It needs sshpass.
Site names are read from the configuration. Labels and label offsets are never matched against fixed values.
Task 6 (redundancy test) and the explanations asked for in Tasks 5 and 7 are not graded. Run it with vr7 in service.
"""
import argparse
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

PES = {"vr1": "172.16.0.1", "vr2": "172.16.0.2", "vr7": "172.16.0.7", "vr8": "172.16.0.8"}
RR = "172.16.0.10"
PRIMARY, BACKUP = PES["vr7"], PES["vr8"]  # site 2
SITE = {"vr1": 1, "vr2": 3, "vr7": 2, "vr8": 2}
PE_IFD = "ge-0/0/5"
INSTANCE, RD_SUFFIX, TARGET = "C5-vpls", 600, "target:65000:600"
TABLE_SIZE, IF_MAC_LIMIT, MAC_AGE = 500, 50, 120
VLANS = {600: "10.5.60", 601: "10.5.61"}
CES = {"vce5-1": 1, "vce5-2": 2, "vce5-3": 3}  # CE -> host address in each VLAN
TASKS = [1, 2, 3, 4, 5, 7]  # Task 6 (redundancy test) is not graded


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
    """show vpls connections (BGP) -> [{site, status, pe}]"""
    res = []
    rows = list(re.finditer(r"^\s*(\d+)\s+(?:rmt|loc)\s+(\S+)", out, re.M))
    for i, row in enumerate(rows):
        body = out[row.end(): rows[i + 1].start() if i + 1 < len(rows) else len(out)]
        pe = re.search(r"Remote PE: ([\d.]+)", body)
        res.append({"site": int(row.group(1)), "status": row.group(2), "pe": pe.group(1) if pe else None})
    return res


def localpref(out, rd, site):
    """Local preference of the first `RD:site:offset` route in `show route ... detail`, or None."""
    blocks = re.split(r"^[ *]*(\S+:\d+:\d+:\d+)/\d+ \(", out, flags=re.M)
    for prefix, body in zip(blocks[1::2], blocks[2::2]):
        m = re.search(r"Localpref: (\d+)", body)
        if prefix.startswith(f"{rd}:{site}:") and m:
            return int(m.group(1))
    return None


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
        self.lab.prefetch([(n, f"show configuration routing-instances {INSTANCE} | display set") for n in PES])
        vpls = rf"^set routing-instances {INSTANCE} protocols vpls"
        for node in PES:
            cfg = self.config(node, f"routing-instances {INSTANCE}")
            self.check_statements(task, node, cfg, {
                f"mac-table-size {TABLE_SIZE}": rf"{vpls} mac-table-size {TABLE_SIZE}$",
                f"interface-mac-limit {IF_MAC_LIMIT}": rf"{vpls} interface-mac-limit {IF_MAC_LIMIT}$",
                f"mac-table-aging-time {MAC_AGE}": rf"{vpls} mac-table-aging-time {MAC_AGE}$",
            })
            self.check(task, cfg.strip() and not active(cfg, rf"{vpls} .*packet-action drop$"),
                       f"{node}: frames above the limits are still forwarded", cfg)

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
        print("\nTask 3: BGP l2vpn signaling")
        pairs = [(n, RR) for n in PES] + [("vrr", lo) for lo in PES.values()]
        self.lab.prefetch([(n, f"show bgp neighbor {p}") for n, p in pairs])
        for node, peer in pairs:
            out = self.lab.run(node, f"show bgp neighbor {peer}")
            m = re.search(r"NLRI for this session: (.*)", out)
            nlri = m.group(1).strip() if m else "session down"
            self.check(3, "l2vpn" in nlri and "inet-unicast" in nlri, f"{node}: NLRI to {peer} = {nlri}", out)
        cfg = self.config("vrr", "routing-instances")
        self.check(3, not active(cfg, r"^set routing-instances \S+ instance-type vpls$"), "vrr: no VPLS instance", cfg)

    # ---- Task 4 ---------------------------------------------------------------------------
    def preference(self, node):
        cfg = self.config(node, f"routing-instances {INSTANCE}")
        for value in re.findall(r" site-preference (\S+)$", cfg, re.M):
            if active(cfg, rf" site-preference {re.escape(value)}$"):
                return {"primary": 65535, "backup": 1}.get(value) or int(value)
        return 100  # the BGP default local preference

    def task4(self):
        print(f"\nTask 4: {INSTANCE}")
        self.lab.prefetch([(n, c) for n in PES for c in (
            f"show configuration routing-instances {INSTANCE} | display set",
            "show configuration protocols | display set", f"show vpls connections instance {INSTANCE}")])
        inst = f"^set routing-instances {INSTANCE}"
        for node, lo in PES.items():
            cfg = self.config(node, f"routing-instances {INSTANCE}")
            self.check_statements(4, node, cfg, {
                "instance-type vpls": rf"{inst} instance-type vpls$",
                "vlan-id all": rf"{inst} vlan-id all$",
                f"RD {lo}:{RD_SUFFIX}": rf"{inst} route-distinguisher {re.escape(lo)}:{RD_SUFFIX}$",
                TARGET: rf"{inst} vrf-target {TARGET}$",
                "site-range 8": rf"{inst} protocols vpls site-range 8$",
                f"site-identifier {SITE[node]}": rf"{inst} protocols vpls site \S+ site-identifier {SITE[node]}$",
                **{f"interface {PE_IFD}.{v}": rf"{inst} interface {re.escape(PE_IFD)}\.{v}$" for v in VLANS},
            })
            self.check_no_stp(4, node)
            multi = active(cfg, rf"{inst} protocols vpls site \S+ multi-homing$")
            if SITE[node] == 2:
                self.check(4, multi, f"{node}: site 2 is multi-homing", cfg)
            else:
                self.check(4, cfg.strip() and not multi and not active(cfg, r" (site-preference|vrf-import) "),
                           f"{node}: no multihoming or path selection configuration", cfg)
        p7, p8 = self.preference("vr7"), self.preference("vr8")
        self.check(4, p7 > p8, f"vr7 has a higher site preference than vr8 ({p7} and {p8})")
        for node, sites in (("vr1", (2, 3)), ("vr2", (1, 2)), ("vr7", (1, 3))):
            out = self.connections(node)
            conns = parse_connections(out)
            for site in sites:
                want = PRIMARY if site == 2 else next(PES[n] for n, s in SITE.items() if s == site)
                up = [c for c in conns if c["site"] == site and c["status"] == "Up" and c["pe"] == want]
                got = ", ".join(f"{c['pe'] or '-'} {c['status']}" for c in conns if c["site"] == site) or "none"
                self.check(4, up, f"{node}: site {site} is Up through {want} ({got})", out)
        self.check_pings(4)

    # ---- Task 5 ---------------------------------------------------------------------------
    def task5(self):
        print("\nTask 5: VPLS state (explanations not graded)")
        out = self.connections("vr8")
        up = [c for c in parse_connections(out) if c["status"] == "Up"]
        self.check(5, INSTANCE in out and not up, "vr8: standby for site 2, no connection is Up", out)
        # `match-prefix` isn't needed: this lab has no other l2vpn routes.
        routes = {n: self.lab.run(n, "show route table bgp.l2vpn.0 detail") for n in ("vrr", "vr1")}
        pref = {}
        for node, out in routes.items():
            for pe, lo in (("vr7", PRIMARY), ("vr8", BACKUP)):
                pref[node, pe] = localpref(out, f"{lo}:{RD_SUFFIX}", 2)
                self.check(5, pref[node, pe] is not None, f"{node}: has the site 2 route of {pe} "
                           f"(local preference {pref[node, pe]})", out)
        a, b = pref["vrr", "vr7"], pref["vrr", "vr8"]
        self.check(5, a is not None and b is not None and a > b, f"vrr: vr7's site 2 route is preferred ({a} over {b})",
                   routes["vrr"])

    # ---- Task 7 ---------------------------------------------------------------------------
    def task7(self):
        print("\nTask 7: MAC table control (explanation not graded)")
        self.check_mac_limit(7)
        self.check_pings(7)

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
    ap = argparse.ArgumentParser(description="Grade the 63-bgp-vpls lab")
    ap.add_argument("--id", required=True, help="netlab multilab ID (containers are clab-ml-<id>-<node>)")
    ap.add_argument("--task", type=int, nargs="*", choices=TASKS, help="tasks to grade (default: 1-5 and 7)")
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
