# BGP-Signaled VPLS with a Multihomed Site - Answer Key

| PE  | Loopback   | CE-facing port | Site | Site ID | Route distinguisher | Site preference |
|-----|------------|----------------|------|---------|---------------------|-----------------|
| vR1 | 172.16.0.1 | ge-0/0/5       | S1   | 1       | 172.16.0.1:600      | -               |
| vR2 | 172.16.0.2 | ge-0/0/5       | S3   | 3       | 172.16.0.2:600      | -               |
| vR7 | 172.16.0.7 | ge-0/0/5       | S2   | 2       | 172.16.0.7:600      | primary         |
| vR8 | 172.16.0.8 | ge-0/0/5       | S2   | 2       | 172.16.0.8:600      | backup          |

All PEs use route target `target:65000:600`. vRR (172.16.0.10) is the route reflector and has no VPLS instance.

> [!NOTE]
> Validated on 2026-12-31 with netlab 26.09 and vJunos-router 23.4R2-S2.1: on a fresh lab `grade.py` passed 9 of 86 checks; after the final configuration below was pushed, it passed all 86 checks. The interface limit of Task 7 was also tested with 140 source MACs. Task 6 (redundancy test) wasn't tested. Labels, MACs and timers will differ in your lab.

## Task 1: Verify underlay

```
show isis adjacency
show ldp session
show route table inet.3 protocol ldp
ping mpls ldp 172.16.0.7 count 3
```

* On vR1, `inet.3` contains `172.16.0.2/32`, `172.16.0.7/32` and `172.16.0.8/32` as `[LDP/9]` routes. The other PEs have the matching routes.
* vRR also has LDP routes to all four PE loopbacks in `inet.3`. It needs them to resolve the BGP next hops of the VPLS routes it reflects.

## Task 2: Attachment circuits

`encapsulation flexible-ethernet-services` allows a different encapsulation on each unit. `vlan-vpls` on a unit makes that VLAN a VPLS attachment circuit.

The same configuration goes on all four PEs:

```
# vR1, vR2, vR7, vR8
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 600 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 600 vlan-id 600
set interfaces ge-0/0/5 unit 601 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 601 vlan-id 601
```

```
show interfaces ge-0/0/5 terse
```

Each unit shows `vpls` as its protocol family.

## Task 3: BGP l2vpn signaling

The address families are preconfigured on each neighbor, not on the group. A family configured on a neighbor replaces every family inherited from the group. So `family l2vpn signaling` at group level has no effect on these sessions, and it has to be added next to `family inet unicast` on each neighbor.

```
# vR1, vR2, vR7, vR8
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family l2vpn signaling
```

```
# vRR
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.1 family l2vpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.2 family l2vpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.7 family l2vpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.8 family l2vpn signaling
```

`family inet unicast` stays on each neighbor, so IPv4 unicast is not affected, but the session resets once when the family list changes.

```
show bgp neighbor 172.16.0.10 | match NLRI
show bgp summary
```

On a PE, `NLRI for this session` and `NLRI advertised by peer` both list `inet-unicast l2vpn` (Junos shows the `l2vpn signaling` family as `l2vpn`). If only one side has the family, it is missing from the negotiated list and no VPLS routes are exchanged.

## Task 4: BGP VPLS `C5-vpls`

* `vrf-target target:65000:600` is attached to every route the PE advertises and decides which received routes it imports. That replaces the neighbor list of LDP VPLS: any PE with the same route target joins the instance.
* `route-distinguisher <loopback>:600` makes each PE's routes unique (see Task 5).
* `site-range 8` is the highest site ID the instance accepts. A route for a site ID above it is not used.
* Each route announces a site ID and a label block. A PE computes the label for each remote site from that block, so no per-pseudowire signaling is needed.
* `vlan-id all` creates a separate learning domain for each VLAN, as in the LDP VPLS lab.
* `no-tunnel-services` makes the instance use label-switched interfaces (`lsi`), one for each remote site.

### Multihoming

vCE5-2 bridges its two uplinks. If vR7 and vR8 both forwarded for S2, a broadcast from vCE5-1 would reach vCE5-2 twice, and vCE5-2 would send each copy back into the VPLS through its other uplink.

In BGP VPLS the choice is made by the two S2 PEs themselves. vR7 and vR8 both configure site 2 with `multi-homing` and announce the same site ID. A PE that receives two routes for the same site ID uses only one of them, chosen by BGP path selection. `site-preference` is sent as the local preference of the route:

* `site-preference primary` = local preference 65535 (vR7)
* `site-preference backup` = local preference 1 (vR8)

Every PE, including vR8, chooses vR7's route for site 2. vR8 sees that it is not the designated PE for its own site, so it keeps its site down and does not forward for S2. vR1 and vR2 need no multihoming configuration.

If vR7 and vR8 used **different** site IDs, the other PEs would see two separate sites. Both PEs would forward and vCE5-2 would close a loop.

```
# vR1 - 172.16.0.1
set routing-instances C5-vpls instance-type vpls
set routing-instances C5-vpls vlan-id all
set routing-instances C5-vpls interface ge-0/0/5.600
set routing-instances C5-vpls interface ge-0/0/5.601
set routing-instances C5-vpls route-distinguisher 172.16.0.1:600
set routing-instances C5-vpls vrf-target target:65000:600
set routing-instances C5-vpls protocols vpls no-tunnel-services
set routing-instances C5-vpls protocols vpls site-range 8
set routing-instances C5-vpls protocols vpls site S1 site-identifier 1
```

```
# vR2 - 172.16.0.2
set routing-instances C5-vpls instance-type vpls
set routing-instances C5-vpls vlan-id all
set routing-instances C5-vpls interface ge-0/0/5.600
set routing-instances C5-vpls interface ge-0/0/5.601
set routing-instances C5-vpls route-distinguisher 172.16.0.2:600
set routing-instances C5-vpls vrf-target target:65000:600
set routing-instances C5-vpls protocols vpls no-tunnel-services
set routing-instances C5-vpls protocols vpls site-range 8
set routing-instances C5-vpls protocols vpls site S3 site-identifier 3
```

```
# vR7 - 172.16.0.7 (S2 primary)
set routing-instances C5-vpls instance-type vpls
set routing-instances C5-vpls vlan-id all
set routing-instances C5-vpls interface ge-0/0/5.600
set routing-instances C5-vpls interface ge-0/0/5.601
set routing-instances C5-vpls route-distinguisher 172.16.0.7:600
set routing-instances C5-vpls vrf-target target:65000:600
set routing-instances C5-vpls protocols vpls no-tunnel-services
set routing-instances C5-vpls protocols vpls site-range 8
set routing-instances C5-vpls protocols vpls site S2 site-identifier 2
set routing-instances C5-vpls protocols vpls site S2 multi-homing
set routing-instances C5-vpls protocols vpls site S2 site-preference primary
```

```
# vR8 - 172.16.0.8 (S2 backup)
set routing-instances C5-vpls instance-type vpls
set routing-instances C5-vpls vlan-id all
set routing-instances C5-vpls interface ge-0/0/5.600
set routing-instances C5-vpls interface ge-0/0/5.601
set routing-instances C5-vpls route-distinguisher 172.16.0.8:600
set routing-instances C5-vpls vrf-target target:65000:600
set routing-instances C5-vpls protocols vpls no-tunnel-services
set routing-instances C5-vpls protocols vpls site-range 8
set routing-instances C5-vpls protocols vpls site S2 site-identifier 2
set routing-instances C5-vpls protocols vpls site S2 multi-homing
set routing-instances C5-vpls protocols vpls site S2 site-preference backup
```

### Verification - PEs

```
show vpls connections instance C5-vpls
show vpls mac-table instance C5-vpls
show route forwarding-table family vpls
```

* On vR1, the connections to site 2 and site 3 are `Up`, and site 2 goes to 172.16.0.7.
* After the CE pings, the MAC table on vR1 has entries for each VLAN separately: the vCE5-1 MAC on `ge-0/0/5.600` / `.601`, and the vCE5-2 and vCE5-3 MACs on the `lsi` interfaces to vR7 and vR2.

### Verification - CEs

```
# vCE5-1
ping 10.5.60.2 count 3
ping 10.5.60.3 count 3
ping 10.5.61.2 count 3
ping 10.5.61.3 count 3
```

Repeat from vCE5-2 and vCE5-3. All pings must succeed, and there must be no duplicate replies (`DUP!`).

### Common mistakes

| Symptom | Cause |
|---------|-------|
| `show bgp neighbor` NLRI shows only `inet-unicast`; `bgp.l2vpn.0` empty | `family l2vpn signaling` configured at group level, which the neighbor-level `family inet unicast` overrides, or configured on the PEs but not on vRR |
| PEs advertise routes but vRR does not reflect them; routes `hidden` on vRR | vRR can't resolve the PE next hops in `inet.3` (no LDP to the PE loopbacks) |
| Commit error on the instance | No `route-distinguisher`, or units without `vlan-vpls` |
| Sites missing from `show vpls connections` | `vrf-target` differs between PEs, so the routes are not imported |
| Connections `NP` (interface h/w not present) and no `lsi` interfaces | `no-tunnel-services` missing |
| Connection `OR` (out of range) | A site ID is higher than the `site-range` of the receiving PE |
| Pseudowires `Up` but CE pings fail; thousands of pps on ge-0/0/5 of vR7 and vR8 | `vlan-id all` missing, so each PE floods between its VLAN 600 and 601 units and vCE5-2 closes the loop |
| `DUP!` pings, MACs moving on vCE5-2 (`show bridge mac-table`) | vR7 and vR8 configured with different site IDs, so both forward for S2 |
| vR8 forwards for S2 although vR7 is up | `site-preference` swapped, or missing on vR7 |

## Task 5: VPLS state

```
# vR1, vR7, vR8
show vpls connections instance C5-vpls
show vpls connections instance C5-vpls extensive
```

```
# vR7 and vR8
show route advertising-protocol bgp 172.16.0.10 table C5-vpls.l2vpn.0 detail
```

```
# vR1 and vRR
show route table bgp.l2vpn.0
```

**`show vpls connections`:**

* vR1 (site 1): connections to site 2 and site 3 are `Up`. The connection to site 2 uses the route from vR7.
* vR7 (site 2): connections to site 1 and site 3 are `Up`.
* vR8 (site 2): its local site is not the designated one (`LN`, local site not designated), so it brings up no connections. vR7's route for site 2 is listed as `RN` (remote site not designated) or similar, because it has the same site ID as vR8's own site. The exact codes depend on the Junos release. Use the legend at the top of the output.

**Local preference:**

* vR7 advertises site 2 with local preference 65535, and vR8 with local preference 1. The value comes from `site-preference primary` and `site-preference backup`.
* Every PE runs the same path selection for site 2, and the highest local preference wins, so all PEs agree on vR7 without any configuration on vR1 and vR2.

**Routes for site 2:** vR1 receives two routes for site 2, for example `172.16.0.7:600:2:1/96` and `172.16.0.8:600:2:1/96`. The format is `RD:site-ID:label-offset`.

Because the route distinguishers differ, these are two prefixes, and vRR reflects both. With the same RD on vR7 and vR8, they would be one prefix, and vRR would reflect only its best path (vR7's). vR1 would then learn about vR8 only after vR7's route was withdrawn and vRR sent the replacement. With unique RDs, every PE already holds the backup route and can fail over by itself.

## Task 6: Redundancy test

```
# vR7
deactivate routing-instances C5-vpls
commit
```

```
# vR8 and vR1
show vpls connections instance C5-vpls
```

```
# vCE5-1
ping 10.5.60.2 count 5
```

* vR7 withdraws its site 2 route. The only remaining route for site 2 is vR8's, so vR8 becomes the designated PE.
* On vR8, the connections to site 1 and site 3 come `Up`. On vR1, the connection to site 2 now goes to 172.16.0.8.
* vCE5-2 is reached through its ge-0/0/6 uplink. A ping might drop while vCE5-2 learns the remote MACs on its other uplink.

```
# vR7
rollback 1
commit
```

* vR7 advertises site 2 again with local preference 65535, so it wins path selection and becomes the designated PE again. vR8 goes back to `LN`.
* Unlike `revert-time` in the LDP VPLS lab, there is no wait: vR7 takes over as soon as its route is received.

## Task 7: MAC table control on every PE

```
# vR1, vR2, vR7, vR8
set routing-instances C5-vpls protocols vpls mac-table-size 500
set routing-instances C5-vpls protocols vpls interface-mac-limit 50
set routing-instances C5-vpls protocols vpls mac-table-aging-time 120
```

* `mac-table-size` counts every MAC in the instance on this PE, from the attachment circuits and the pseudowires. The default is 5120.
* `interface-mac-limit` at instance level is the default for each attachment circuit, so ge-0/0/5.600 and ge-0/0/5.601 can have 50 MACs each. The default is 1024. Junos won't commit an interface limit larger than the table, so with a table of 500 this statement is needed in any case.
* `mac-table-aging-time` counts from the last frame received from a MAC. When it runs out, the PE removes the MAC, and floods frames to that host until it sends again. The default is 300 seconds.

**No `packet-action`:** by default, a frame from a new source MAC is still forwarded when a limit is reached, only the MAC isn't learned. The limit protects the table, not the network. With `packet-action drop`, as in labs 61 and 62, it also blocks the new hosts.

**Replies to a host that wasn't learned:** the PE has no entry for the host, so the replies are unknown unicast, and the PE floods them to all of its attachment circuits in that VLAN. The host stays reachable, but the other hosts there also see its traffic. A PE that did learn the MAC over a pseudowire doesn't have to flood.

```
show vpls mac-table instance C5-vpls count
show l2-learning instance detail C5-vpls
show l2-learning interface
```

* `show l2-learning instance detail` lists a MAC limit of 500 and `mac age: 120000` (milliseconds).
* `show l2-learning interface` lists a MAC limit of 50 for both units of ge-0/0/5, without the flag `AD` (packet action drop). The `lsi` interfaces of the pseudowires have no limit.
* The counts stay well under the limits, so all pings from Task 4 still succeed.

In the validation run, vCE5-1's VLAN 600 sent from 140 more MACs. vR1 stopped at 50 on ge-0/0/5.600, but vR2 and vR7 learned all of them over the pseudowire, and a new host at S1 could still ping S2 and S3.

## Final configuration

```
# vR1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 600 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 600 vlan-id 600
set interfaces ge-0/0/5 unit 601 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 601 vlan-id 601
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family l2vpn signaling
set routing-instances C5-vpls instance-type vpls
set routing-instances C5-vpls vlan-id all
set routing-instances C5-vpls interface ge-0/0/5.600
set routing-instances C5-vpls interface ge-0/0/5.601
set routing-instances C5-vpls route-distinguisher 172.16.0.1:600
set routing-instances C5-vpls vrf-target target:65000:600
set routing-instances C5-vpls protocols vpls no-tunnel-services
set routing-instances C5-vpls protocols vpls site-range 8
set routing-instances C5-vpls protocols vpls mac-table-size 500
set routing-instances C5-vpls protocols vpls interface-mac-limit 50
set routing-instances C5-vpls protocols vpls mac-table-aging-time 120
set routing-instances C5-vpls protocols vpls site S1 site-identifier 1
```

```
# vR2
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 600 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 600 vlan-id 600
set interfaces ge-0/0/5 unit 601 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 601 vlan-id 601
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family l2vpn signaling
set routing-instances C5-vpls instance-type vpls
set routing-instances C5-vpls vlan-id all
set routing-instances C5-vpls interface ge-0/0/5.600
set routing-instances C5-vpls interface ge-0/0/5.601
set routing-instances C5-vpls route-distinguisher 172.16.0.2:600
set routing-instances C5-vpls vrf-target target:65000:600
set routing-instances C5-vpls protocols vpls no-tunnel-services
set routing-instances C5-vpls protocols vpls site-range 8
set routing-instances C5-vpls protocols vpls mac-table-size 500
set routing-instances C5-vpls protocols vpls interface-mac-limit 50
set routing-instances C5-vpls protocols vpls mac-table-aging-time 120
set routing-instances C5-vpls protocols vpls site S3 site-identifier 3
```

```
# vR7
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 600 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 600 vlan-id 600
set interfaces ge-0/0/5 unit 601 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 601 vlan-id 601
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family l2vpn signaling
set routing-instances C5-vpls instance-type vpls
set routing-instances C5-vpls vlan-id all
set routing-instances C5-vpls interface ge-0/0/5.600
set routing-instances C5-vpls interface ge-0/0/5.601
set routing-instances C5-vpls route-distinguisher 172.16.0.7:600
set routing-instances C5-vpls vrf-target target:65000:600
set routing-instances C5-vpls protocols vpls no-tunnel-services
set routing-instances C5-vpls protocols vpls site-range 8
set routing-instances C5-vpls protocols vpls mac-table-size 500
set routing-instances C5-vpls protocols vpls interface-mac-limit 50
set routing-instances C5-vpls protocols vpls mac-table-aging-time 120
set routing-instances C5-vpls protocols vpls site S2 site-identifier 2
set routing-instances C5-vpls protocols vpls site S2 multi-homing
set routing-instances C5-vpls protocols vpls site S2 site-preference primary
```

```
# vR8
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 600 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 600 vlan-id 600
set interfaces ge-0/0/5 unit 601 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 601 vlan-id 601
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family l2vpn signaling
set routing-instances C5-vpls instance-type vpls
set routing-instances C5-vpls vlan-id all
set routing-instances C5-vpls interface ge-0/0/5.600
set routing-instances C5-vpls interface ge-0/0/5.601
set routing-instances C5-vpls route-distinguisher 172.16.0.8:600
set routing-instances C5-vpls vrf-target target:65000:600
set routing-instances C5-vpls protocols vpls no-tunnel-services
set routing-instances C5-vpls protocols vpls site-range 8
set routing-instances C5-vpls protocols vpls mac-table-size 500
set routing-instances C5-vpls protocols vpls interface-mac-limit 50
set routing-instances C5-vpls protocols vpls mac-table-aging-time 120
set routing-instances C5-vpls protocols vpls site S2 site-identifier 2
set routing-instances C5-vpls protocols vpls site S2 multi-homing
set routing-instances C5-vpls protocols vpls site S2 site-preference backup
```

```
# vRR
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.1 family l2vpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.2 family l2vpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.7 family l2vpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.8 family l2vpn signaling
```
