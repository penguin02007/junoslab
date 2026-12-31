# LDP-Signaled VPLS - Answer Key

| PE  | Loopback    | CE-facing port | CE     | CE address     | VPLS neighbors                     |
|-----|-------------|----------------|--------|----------------|------------------------------------|
| vR1 | 172.16.0.1  | ge-0/0/5.0     | vCE2-1 | 10.10.10.21/24 | 172.16.0.2, 172.16.0.7, 172.16.0.8 |
| vR2 | 172.16.0.2  | ge-0/0/5.0     | vCE2-2 | 10.10.10.22/24 | 172.16.0.1, 172.16.0.7, 172.16.0.8 |
| vR7 | 172.16.0.7  | ge-0/0/5.0     | vCE2-5 | 10.10.10.25/24 | 172.16.0.1, 172.16.0.2, 172.16.0.8 |
| vR8 | 172.16.0.8  | ge-0/0/5.0     | vCE3-1 | 10.10.10.31/24 | 172.16.0.1, 172.16.0.2, 172.16.0.7 |

The filter and policer names, and the raised table size of 100, are examples: any filter and policer name works, and any size above 16.

> [!NOTE]
> Validated on 2026-12-31 with netlab 26.09 and vJunos-router 23.4R2-S2.1: on a fresh lab `grade.py` passed none of the 66 checks (LDP was still converging); after the final configuration below was pushed, it passed all 66 checks. MAC aging was also tested. The 16-entry limit of Task 4.1 and the policer under load weren't tested. Labels, MACs and timers will differ in your lab.

## Task 1: Verify underlay

* Every core link should have an IS-IS adjacency.
* Every LDP session to a directly connected neighbor should be in `Operational`.
* `inet.3` on each PE has an LDP route to the loopback of each of the other three PEs.

```
show isis adjacency
show ldp session
show route table inet.3 protocol ldp
```

On vR1, for example, `inet.3` must contain `172.16.0.2/32`, `172.16.0.7/32` and `172.16.0.8/32` as `[LDP/9]` routes. vR7 and vR8 are reached over the vR8 link (ge-0/0/3.118) or through vR2.

```
ping mpls ldp 172.16.0.8 count 3
```

## Task 2: LDP-signaled VPLS `blue-vpls`

On each PE:
* Enable VPLS attachment circuit on CE facing interface (untagged: `ethernet-vpls` encapsulation, `family vpls` on unit 0).
* Enable LDP on `lo0.0` so PEs can form targeted LDP sessions to each other's loopbacks, which carry FEC 128 pseudowire labels.
* Create VPLS instance with the other three PEs as neighbors. Configure `no-tunnel-services`: vMX has no tunnel PIC, so the instance has to use label-switched interfaces (`lsi`).

```
# vR1 - 172.16.0.1
delete interfaces ge-0/0/5 unit 0
set interfaces ge-0/0/5 encapsulation ethernet-vpls
set interfaces ge-0/0/5 unit 0 family vpls
set protocols ldp interface lo0.0
set routing-instances blue-vpls instance-type vpls
set routing-instances blue-vpls interface ge-0/0/5.0
set routing-instances blue-vpls protocols vpls vpls-id 100
set routing-instances blue-vpls protocols vpls no-tunnel-services
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.2
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.7
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.8
```

```
# vR2 - 172.16.0.2
delete interfaces ge-0/0/5 unit 0
set interfaces ge-0/0/5 encapsulation ethernet-vpls
set interfaces ge-0/0/5 unit 0 family vpls
set protocols ldp interface lo0.0
set routing-instances blue-vpls instance-type vpls
set routing-instances blue-vpls interface ge-0/0/5.0
set routing-instances blue-vpls protocols vpls vpls-id 100
set routing-instances blue-vpls protocols vpls no-tunnel-services
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.1
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.7
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.8
```

```
# vR7 - 172.16.0.7
delete interfaces ge-0/0/5 unit 0
set interfaces ge-0/0/5 encapsulation ethernet-vpls
set interfaces ge-0/0/5 unit 0 family vpls
set protocols ldp interface lo0.0
set routing-instances blue-vpls instance-type vpls
set routing-instances blue-vpls interface ge-0/0/5.0
set routing-instances blue-vpls protocols vpls vpls-id 100
set routing-instances blue-vpls protocols vpls no-tunnel-services
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.1
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.2
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.8
```

```
# vR8 - 172.16.0.8
delete interfaces ge-0/0/5 unit 0
set interfaces ge-0/0/5 encapsulation ethernet-vpls
set interfaces ge-0/0/5 unit 0 family vpls
set protocols ldp interface lo0.0
set routing-instances blue-vpls instance-type vpls
set routing-instances blue-vpls interface ge-0/0/5.0
set routing-instances blue-vpls protocols vpls vpls-id 100
set routing-instances blue-vpls protocols vpls no-tunnel-services
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.1
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.2
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.7
```

> `vlan-id all` and `protocols vpls encapsulation-type ethernet-vlan` are for **tagged** (`vlan-vpls`) attachment circuits, as in the `62-ldp-vpls-multihoming` lab. This lab's attachment circuits are untagged (`ethernet-vpls`), so neither is needed and the encapsulation type stays at its default, `ethernet`.

### Verification - any PE

* `show ldp neighbor` lists the other three PE loopbacks with interface `lo0.0`: these are the extended (targeted) LDP neighbors.
* `show ldp session` lists sessions to the other three PE loopbacks, all `Operational`.
* `show ldp database l2circuit session <PE>` shows an input and an output label for `VC 100` with each remote PE: the FEC 128 labels for `vpls-id 100`.
* `show vpls connections` shows the local interface `ge-0/0/5.0` and three neighbors, each with status `Up` and its own `lsi` interface.
* After the CEs ping each other, the MAC table holds four MACs: one learned on `ge-0/0/5.0` and three learned on `lsi` interfaces.

```
show ldp neighbor
show ldp session
show ldp database l2circuit session 172.16.0.8
show vpls connections instance blue-vpls
show vpls mac-table instance blue-vpls
show route forwarding-table family vpls
```

`show route forwarding-table family vpls` lists the local interface, the `lsi` interfaces and the learned MACs. The `default` destination is used for frames classified as BUM, which are flooded to all interfaces.

### Verification - CEs

```
# vCE2-1
ping 10.10.10.22 count 3
ping 10.10.10.25 count 3
ping 10.10.10.31 count 3
```

Repeat from vCE2-2, vCE2-5 and vCE3-1. All pings must succeed.

### Common mistakes

| Symptom | Cause |
|---------|-------|
| No targeted LDP session to the remote PE loopbacks; connections show `OL` (no outgoing label) | `protocols ldp interface lo0.0` missing |
| Connections down and no `lsi` interfaces created | `no-tunnel-services` missing (vMX has no tunnel PIC) |
| Connection to one PE shows `OL` while its targeted LDP session is up | `vpls-id` differs between the two PEs, so the FEC 128 labels don't match |
| Commit error on ge-0/0/5 | Old `unit 0` or `family inet` left on the port, or `encapsulation ethernet-vpls` missing |

## Task 3: Flood filter on vR8

A flood filter is applied with `forwarding-options family vpls flood input` and only sees traffic the instance floods (BUM). Unicast to known MACs bypasses it, so the filter does not need to match on the traffic type. Matching `interface ge-0/0/5.0` limits the policer to BUM from vCE3-1. The `default` term accepts everything else, so BUM from vCE2-1, vCE2-2 and vCE2-5 (arriving on `lsi` interfaces) is not affected.

```
# vR8
set firewall policer bum-1m if-exceeding bandwidth-limit 1m burst-size-limit 15k
set firewall policer bum-1m then discard
set firewall family vpls filter vce3-1-bum term vce3-1 from interface ge-0/0/5.0
set firewall family vpls filter vce3-1-bum term vce3-1 then policer bum-1m
set firewall family vpls filter vce3-1-bum term vce3-1 then count vce3-1-bum
set firewall family vpls filter vce3-1-bum term default then accept
set routing-instances blue-vpls forwarding-options family vpls flood input vce3-1-bum
```

### Verification

```
# vCE3-1 - generate broadcasts (ARP)
clear arp
ping 10.10.10.21 count 3
```

```
# vR8
show firewall filter vce3-1-bum
show vpls statistics instance blue-vpls
```

* The `vce3-1-bum` counter increments with each ARP broadcast from vCE3-1.
* The `bum-1m` policer counter stays at 0 at ping rates and only increments above 1 Mbps of BUM traffic.
* Running `clear arp` and pinging from vCE2-1 does **not** increment `vce3-1-bum`.

## Task 4: MAC limits on vR8

### 4.1 Instance MAC table limited to 16

By default, each VPLS instance can hold 5120 MAC addresses, and once the table is full, frames from new source MACs are still **forwarded**, only without being learned. `packet-action drop` changes that to dropping them.

16 is the smallest `mac-table-size` Junos accepts. The instance's default per-interface limit (`interface-mac-limit`) is 1024, and Junos won't commit a per-interface limit larger than the table size. Set the instance-level `interface-mac-limit` to 16 or less at the same time:

```
# vR8
set routing-instances blue-vpls protocols vpls mac-table-size 16
set routing-instances blue-vpls protocols vpls interface-mac-limit 16
set routing-instances blue-vpls protocols vpls mac-table-size packet-action drop
```

Without the second line, the commit fails with:

```
Interface mac limit (1024) is more than the mac table size (16) for blue-vpls
```

```
# vR8
clear vpls mac-table instance blue-vpls
show vpls mac-table instance blue-vpls
show vpls mac-table instance blue-vpls count
```

**Does any CE lose connectivity?** No. The VPLS domain has only four MACs, one per CE, and vR8 learns all four: vCE3-1 locally on `ge-0/0/5.0`, and the other three over their `lsi` pseudowires. Four entries are well under the 16-entry limit, so no source MAC is dropped and every CE can still ping every other CE.

The table would only fill once vR8 sees more than 16 source MACs, for example a switch with many hosts behind one CE. With `packet-action drop`, vR8 would then drop frames from each new source MAC instead of forwarding the frames without learning it. Hosts already in the table would keep working; new ones would lose connectivity through vR8.

`show vpls mac-table instance blue-vpls count` shows 4 entries, against a limit of 16.

### 4.2 vCE3-1 attachment circuit limited to 1 MAC

```
# vR8
set routing-instances blue-vpls protocols vpls interface ge-0/0/5.0 interface-mac-limit 1 packet-action drop
```

vCE3-1 has a single MAC on ge-0/0/5, so this limit does not affect its traffic. It guards against a CE that starts sending from several source MACs, such as a switch or bridge behind vCE3-1.

### 4.3 Raise the table size and restore connectivity

```
# vR8
set routing-instances blue-vpls protocols vpls mac-table-size 100
set routing-instances blue-vpls protocols vpls interface-mac-limit 100
```

```
# vR8
clear vpls mac-table instance blue-vpls
show vpls mac-table instance blue-vpls count
```

* The count is still 4 MACs (1 local, 3 remote); only the limit has changed.
* `interface-mac-limit` is raised with the table, to the same value, so no single interface is limited below the table size. `packet-action drop` from 4.1 stays in place.
* All CEs can ping each other again (repeat the Task 2 CE pings).

### 4.4 MAC aging

```
# vR8
set routing-instances blue-vpls protocols vpls mac-table-aging-time 60
```

`mac-table-aging-time` counts from the last frame received from a MAC. When it runs out, the PE removes the MAC, and floods frames to that host until it sends again. The default is 300 seconds. With 60 seconds, vR8 frees the entries of idle hosts sooner, at the price of more flooding.

* `show l2-learning instance detail blue-vpls` lists `mac age: 60000` (milliseconds).
* Stop all pings, and the entries disappear from `show vpls mac-table instance blue-vpls` a minute or two later: Junos checks for idle entries periodically, not at the exact second.
* **A frame to a MAC that has aged out** is unknown unicast, so vR8 floods it. The host still gets it, and its reply puts the MAC back in the table. Connectivity isn't lost.

## Final configuration

```
# vR1
delete interfaces ge-0/0/5 unit 0
set interfaces ge-0/0/5 encapsulation ethernet-vpls
set interfaces ge-0/0/5 unit 0 family vpls
set protocols ldp interface lo0.0
set routing-instances blue-vpls instance-type vpls
set routing-instances blue-vpls interface ge-0/0/5.0
set routing-instances blue-vpls protocols vpls vpls-id 100
set routing-instances blue-vpls protocols vpls no-tunnel-services
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.2
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.7
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.8
```

```
# vR2
delete interfaces ge-0/0/5 unit 0
set interfaces ge-0/0/5 encapsulation ethernet-vpls
set interfaces ge-0/0/5 unit 0 family vpls
set protocols ldp interface lo0.0
set routing-instances blue-vpls instance-type vpls
set routing-instances blue-vpls interface ge-0/0/5.0
set routing-instances blue-vpls protocols vpls vpls-id 100
set routing-instances blue-vpls protocols vpls no-tunnel-services
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.1
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.7
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.8
```

```
# vR7
delete interfaces ge-0/0/5 unit 0
set interfaces ge-0/0/5 encapsulation ethernet-vpls
set interfaces ge-0/0/5 unit 0 family vpls
set protocols ldp interface lo0.0
set routing-instances blue-vpls instance-type vpls
set routing-instances blue-vpls interface ge-0/0/5.0
set routing-instances blue-vpls protocols vpls vpls-id 100
set routing-instances blue-vpls protocols vpls no-tunnel-services
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.1
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.2
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.8
```

```
# vR8
delete interfaces ge-0/0/5 unit 0
set interfaces ge-0/0/5 encapsulation ethernet-vpls
set interfaces ge-0/0/5 unit 0 family vpls
set protocols ldp interface lo0.0
set routing-instances blue-vpls instance-type vpls
set routing-instances blue-vpls interface ge-0/0/5.0
set routing-instances blue-vpls protocols vpls vpls-id 100
set routing-instances blue-vpls protocols vpls no-tunnel-services
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.1
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.2
set routing-instances blue-vpls protocols vpls neighbor 172.16.0.7
set firewall policer bum-1m if-exceeding bandwidth-limit 1m burst-size-limit 15k
set firewall policer bum-1m then discard
set firewall family vpls filter vce3-1-bum term vce3-1 from interface ge-0/0/5.0
set firewall family vpls filter vce3-1-bum term vce3-1 then policer bum-1m
set firewall family vpls filter vce3-1-bum term vce3-1 then count vce3-1-bum
set firewall family vpls filter vce3-1-bum term default then accept
set routing-instances blue-vpls forwarding-options family vpls flood input vce3-1-bum
set routing-instances blue-vpls protocols vpls mac-table-size 100
set routing-instances blue-vpls protocols vpls mac-table-size packet-action drop
set routing-instances blue-vpls protocols vpls interface-mac-limit 100
set routing-instances blue-vpls protocols vpls mac-table-aging-time 60
set routing-instances blue-vpls protocols vpls interface ge-0/0/5.0 interface-mac-limit 1 packet-action drop
```
