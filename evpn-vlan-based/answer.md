# EVPN VLAN-Based Service - Answer Key

| PE  | Loopback   | C8 site | ESI                           | LACP system ID    | C8 unit | C9 unit      | C8 RD          | C9 RD          |
|-----|------------|---------|-------------------------------|-------------------|---------|--------------|----------------|----------------|
| vR1 | 172.16.0.1 | S1      | 00:00:00:00:00:00:00:00:08:01 | 00:00:00:00:08:01 | ae0.800 | ge-0/0/6.900 | 172.16.0.1:800 | 172.16.0.1:900 |
| vR8 | 172.16.0.8 | S1      | 00:00:00:00:00:00:00:00:08:01 | 00:00:00:00:08:01 | ae0.800 |              | 172.16.0.8:800 |                |
| vR2 | 172.16.0.2 | S2      | 00:00:00:00:00:00:00:00:08:02 | 00:00:00:00:08:02 | ae0.801 |              | 172.16.0.2:800 |                |
| vR7 | 172.16.0.7 | S2      | 00:00:00:00:00:00:00:00:08:02 | 00:00:00:00:08:02 | ae0.801 | ge-0/0/6.900 | 172.16.0.7:800 | 172.16.0.7:900 |

`C8-evpn` uses `target:65000:800` and `C9-evpn` uses `target:65000:900`. The ESI and LACP system ID values are examples: any value works if both PEs of a site use the same one and the two sites differ.

> [!NOTE]
> Validated on 2026-12-19 with netlab 26.09 and vJunos-router 23.4R2-S2.1: every configuration in this key was committed on a live lab, and the outputs below were observed. Labels, MACs and timers will differ in your lab.
> The Task 6 DF election was added and validated on a live lab on 2026-12-23. The Task 7 failure on vR8 that follows from it has not been validated yet.

## Task 1: Verify underlay

```
show isis adjacency
show ldp session
show route table inet.3 protocol ldp
ping mpls ldp 172.16.0.7 count 3
```

* Every core link has an IS-IS adjacency and an `Operational` LDP session.
* Each PE has `[LDP/9]` routes in `inet.3` to the other three PE loopbacks, and vRR has routes to all four.

## Task 2: BGP EVPN signaling

netlab configures `family inet unicast` on each neighbor. A family on a neighbor replaces every family from the group, so `family evpn signaling` has to go on the neighbor too.

```
# vR1, vR2, vR7, vR8
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
```

```
# vRR
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.1 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.2 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.7 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.8 family evpn signaling
```

```
show bgp neighbor 172.16.0.10 | match NLRI
```

`NLRI for this session` lists `inet-unicast evpn`. The session resets once when the family is added.

## Task 3: All-active multihoming for C8

The CE runs LACP on `ae0` over its two uplinks. It only forms one bundle if both PEs of the site present themselves as one LACP partner, so both use the same `lacp system-id`.

The Ethernet segment identifier (ESI) names the link bundle in EVPN. Both PEs of a site configure the same 10-byte ESI. The first byte `00` is type 0, a value set by hand. `esi all-active` lets both PEs forward unicast for the segment. Without it the segment is single-active, and only the designated forwarder forwards.

netlab created `unit 0` and an `mtu` on ge-0/0/5. A LAG member can't have units or its own MTU (`Setting mtu on ae child device is not allowed`), so the port is cleared first.

```
# vR1, vR8 - site 1
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 esi 00:00:00:00:00:00:00:00:08:01
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:08:01
set interfaces ae0 unit 800 encapsulation vlan-bridge
set interfaces ae0 unit 800 vlan-id 800
```

```
# vR2, vR7 - site 2
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 esi 00:00:00:00:00:00:00:00:08:02
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:08:02
set interfaces ae0 unit 801 encapsulation vlan-bridge
set interfaces ae0 unit 801 vlan-id 801
```

```
show lacp interfaces ae0
show interfaces ae0 terse
```

* On each PE, `ae0` is up with ge-0/0/5 `Collecting distributing`.
* On each C8 CE, `show lacp interfaces ae0` shows both ge-0/0/5 and ge-0/0/6 `Collecting distributing`, with the same partner system ID.

## Task 4: EVPN instance `C8-evpn`

* `instance-type evpn` is a MAC-VRF with exactly one broadcast domain: the VLAN-based service. Its `vlan-id` is the VLAN of the domain, and it must be the same on every PE of the instance.
* The unit's `vlan-id` is the tag on the wire to the CE, so it only has to match the local CE. When it differs from the instance VLAN, the PE swaps the tag: site 2's unit shows `In(swap .800) Out(swap .801)` in `show interfaces ae0.801`.
* `protocols evpn` must exist in an `instance-type evpn`, but nothing needs to be listed under it: every interface of the instance is an EVPN interface, and its ESI comes from `ae0`. `protocols evpn interface` is only needed for per-interface EVPN options.

```
# vR1 - 172.16.0.1
set routing-instances C8-evpn instance-type evpn
set routing-instances C8-evpn vlan-id 800
set routing-instances C8-evpn interface ae0.800
set routing-instances C8-evpn route-distinguisher 172.16.0.1:800
set routing-instances C8-evpn vrf-target target:65000:800
set routing-instances C8-evpn protocols evpn
```

```
# vR8 - 172.16.0.8
set routing-instances C8-evpn instance-type evpn
set routing-instances C8-evpn vlan-id 800
set routing-instances C8-evpn interface ae0.800
set routing-instances C8-evpn route-distinguisher 172.16.0.8:800
set routing-instances C8-evpn vrf-target target:65000:800
set routing-instances C8-evpn protocols evpn
```

```
# vR2 - 172.16.0.2
set routing-instances C8-evpn instance-type evpn
set routing-instances C8-evpn vlan-id 800
set routing-instances C8-evpn interface ae0.801
set routing-instances C8-evpn route-distinguisher 172.16.0.2:800
set routing-instances C8-evpn vrf-target target:65000:800
set routing-instances C8-evpn protocols evpn
```

```
# vR7 - 172.16.0.7
set routing-instances C8-evpn instance-type evpn
set routing-instances C8-evpn vlan-id 800
set routing-instances C8-evpn interface ae0.801
set routing-instances C8-evpn route-distinguisher 172.16.0.7:800
set routing-instances C8-evpn vrf-target target:65000:800
set routing-instances C8-evpn protocols evpn
```

```
# vCE8-1
ping 192.168.100.2 count 3
```

The ping succeeds without `DUP!` replies, and the same from vCE8-2.

## Task 5: EVPN instance `C9-evpn`

* C9 needs its own instance: in the VLAN-based service, one EVPN instance carries one VLAN. Its own route target keeps C9's routes out of `C8-evpn` and the other way round.
* As in Task 4, the instance needs a `protocols evpn` stanza, even with nothing under it. Without it the commit fails with `Protocol EVPN must be configured in the evpn instance`.
* netlab created `unit 0` without a VLAN ID on ge-0/0/6, which a tagged interface doesn't accept, so the port is cleared first.
* The sites are single-homed, so there is no ESI: the interface belongs to the null ESI `00:00:00:00:00:00:00:00:00:00`.

```
# vR1 - 172.16.0.1
delete interfaces ge-0/0/6
set interfaces ge-0/0/6 flexible-vlan-tagging
set interfaces ge-0/0/6 encapsulation flexible-ethernet-services
set interfaces ge-0/0/6 unit 900 encapsulation vlan-bridge
set interfaces ge-0/0/6 unit 900 vlan-id 900
set routing-instances C9-evpn instance-type evpn
set routing-instances C9-evpn vlan-id 900
set routing-instances C9-evpn interface ge-0/0/6.900
set routing-instances C9-evpn route-distinguisher 172.16.0.1:900
set routing-instances C9-evpn vrf-target target:65000:900
set routing-instances C9-evpn protocols evpn
```

```
# vR7 - 172.16.0.7
delete interfaces ge-0/0/6
set interfaces ge-0/0/6 flexible-vlan-tagging
set interfaces ge-0/0/6 encapsulation flexible-ethernet-services
set interfaces ge-0/0/6 unit 900 encapsulation vlan-bridge
set interfaces ge-0/0/6 unit 900 vlan-id 900
set routing-instances C9-evpn instance-type evpn
set routing-instances C9-evpn vlan-id 900
set routing-instances C9-evpn interface ge-0/0/6.900
set routing-instances C9-evpn route-distinguisher 172.16.0.7:900
set routing-instances C9-evpn vrf-target target:65000:900
set routing-instances C9-evpn protocols evpn
```

```
# vCE9-1
ping 192.168.100.2 count 3
```

```
# vR1
show evpn database instance C8-evpn
show evpn database instance C9-evpn
```

* The ping succeeds without `DUP!` replies.
* If both instances used the same route target, each would import the other's routes: `show evpn database instance C9-evpn` would also list the C8 MACs, under VLAN 800. Forwarding still stays apart in this lab, because the routes carry different Ethernet tags (800 and 900), but the instances no longer hold only their own customer's state. The grader checks the databases for this.
* `C8-evpn` holds only the MACs of vCE8-1 and vCE8-2, and `C9-evpn` only those of vCE9-1 and vCE9-2.

## Task 6: EVPN state

**Designated forwarder:** the default election (`mod`) orders the PEs of a segment by address, and the instance VLAN modulo the number of PEs picks the DF: 800 mod 2 = 0, the first PE. So by default vR1 is the DF for site 1 and vR2 for site 2, whatever you configure, as long as the VLAN and the addresses stay the same.

To steer it, both segments switch to preference-based election: each PE sets a value on its ESI, and the PE with the highest value is the DF. Both PEs of a segment must use the same election type: if they disagree, the segment falls back to the default election.

```
# vR1
set interfaces ae0 esi df-election-type preference value 100
# vR8
set interfaces ae0 esi df-election-type preference value 200
# vR2
set interfaces ae0 esi df-election-type preference value 100
# vR7
set interfaces ae0 esi df-election-type preference value 200
```

```
# vR1
show evpn instance extensive
show evpn database
show route table C8-evpn.evpn.0
show route table C9-evpn.evpn.0
show route table bgp.evpn.0
```

**Check the election:** on either PE of a site, `show evpn instance C8-evpn extensive` shows the algorithm, the DF and the backup, each with its preference:

```
# vR8 (vR1 shows the same)
show evpn instance C8-evpn extensive
...
    ESI: 00:00:00:00:00:00:00:00:08:01
      Status: Resolved by IFL ae0.800
      Local interface: ae0.800, Status: Up/Forwarding
      Number of remote PEs connected: 1
        Remote-PE        MAC-label  Aliasing-label  Mode
        172.16.0.1       300208     300208          all-active
      DF Election Algorithm: Preference based
      Designated forwarder: 172.16.0.8, Preference: 200
      Backup forwarder: 172.16.0.1, Preference: 100
```

```
# vR7 (vR2 shows the same)
show evpn instance C8-evpn extensive | match "ESI:|DF Election|forwarder"
    ESI: 00:00:00:00:00:00:00:00:08:01
    ESI: 00:00:00:00:00:00:00:00:08:02
      DF Election Algorithm: Preference based
      Designated forwarder: 172.16.0.7, Preference: 200
      Backup forwarder: 172.16.0.2, Preference: 100
```

* Both PEs of a segment must agree on the DF. The PEs of the other site list the ESI with no DF: only the segment's own PEs elect one.
* `DF Election Algorithm: Preference based` confirms that the segment's PEs agreed on the election type. Without `df-election-type` on both PEs, the segment stays on the default election and the DF doesn't move.
* `show evpn instance C8-evpn designated-forwarder` is the short form: one `Designated forwarder:` line per local segment.

Each PE advertises its election type and preference in the DF Election extended community of its Type 4 route, which is how the two PEs of a segment learn each other's value:

```
# vR1
show route table bgp.evpn.0 match-prefix 4:* extensive | match "^4:|DF election"
4:172.16.0.1:0::0801:172.16.0.1/296 ES (1 entry, 1 announced)
     Communities: es-import-target:0-0-0-0-0-0 DF election:preference(0x2):100
4:172.16.0.8:0::0801:172.16.0.8/296 ES (1 entry, 0 announced)
                Communities: es-import-target:0-0-0-0-0-0 DF election:preference(0x2):200
```

* The non-DF still forwards known unicast in both directions. It drops BUM frames arriving from the core towards the CE, so the CE gets each flooded frame once.

**MAC learning on vR1:** in `C8-evpn`, vCE8-2's MAC has the active source `00:00:00:00:00:00:00:00:08:02`, the ESI of site 2. Both vR2 and vR7 advertise it against the segment, so vR1 can send to either one (aliasing), and if one PE fails it withdraws the segment for all MACs at once (mass withdrawal). In `C9-evpn`, vCE9-2's MAC has the active source `172.16.0.7`: site 2 is single-homed, so the MAC belongs to one PE.

**Route types:**

| Type | Name                     | C8 | C9 | Used for |
|------|--------------------------|----|----|----------|
| 1    | Ethernet auto-discovery  | yes | no | Per ESI: mass withdrawal and the all-active mode. Per EVI: aliasing |
| 2    | MAC/IP advertisement     | yes | yes | MAC addresses, with the IP address that the PE snoops from the CE's ARP. There is no IRB, but the PE still learns the IP |
| 3    | Inclusive multicast      | yes | yes | Where to flood BUM traffic for the instance |
| 4    | Ethernet segment         | yes | no | DF election. Only the PEs on the same segment import it |

C9 has no Type 1 or Type 4 routes, because both of them describe an Ethernet segment, and a single-homed site has none. Type 4 routes don't appear in `C8-evpn.evpn.0` either: only the PEs of the segment import them, so look for them in `bgp.evpn.0`. No PE has Type 5 routes, because nothing routes in this lab.

The second field of a Type 2 or Type 3 route is the Ethernet tag, which is the instance VLAN: `2:172.16.0.2:800::800::<mac>` for C8, `::900::` for C9.

**A third VLAN for C8:** in the VLAN-based service, it needs a new EVPN instance with its own route distinguisher and route target on every PE of the customer, and its own set of Type 2 and Type 3 routes. With many VLANs per customer this adds up, which is what the VLAN-aware service (one instance, many VLANs) avoids.

## Task 7: Link failure

```
# vR8
set interfaces ge-0/0/5 disable
commit
```

```
# vR1, vR2
show evpn instance C8-evpn extensive
show route table bgp.evpn.0
```

* vCE8-1 keeps reaching vCE8-2 through vR1. LACP on vCE8-1 removes ge-0/0/6 from the bundle.
* vR1 becomes the designated forwarder for site 1, because it is the only PE left on the segment, despite its lower preference.
* vR8 has no attachment circuit left in `C8-evpn`, so it withdraws every C8 route it originated: the Type 1 per-ESI and per-EVI routes and the Type 4 route for segment `::08:01`, its Type 2 routes and its Type 3 route. On vR2, `show route table bgp.evpn.0 | match "^[1-4]:172.16.0.8:"` returns nothing.
* The withdrawal of the Type 1 per-ESI route removes vR8 from the segment's next hops for every MAC of the segment at once, without waiting for each Type 2 route (mass withdrawal). vR2 keeps vCE8-1's MAC against ESI `::08:01`, now reached through vR1 only.

```
# vR8
delete interfaces ge-0/0/5 disable
commit
```

After the link comes back, vR8 advertises its routes again and, with the higher preference, takes the DF role for site 1 back from vR1.

## Task 8: MAC flap suppression

* Each Type 2 route can carry a MAC mobility extended community with a sequence number. When a MAC address shows up behind a different PE or ESI, the PE that learns it advertises it with a higher sequence number, and the others treat it as a move.
* `duplicate-mac-detection` counts these moves per MAC address. When a MAC moves `detection-threshold` times within `detection-window` seconds, the PE marks it as a duplicate and stops advertising it: `show evpn database mac-address <mac> extensive` shows `State: 0x1 <Duplicate-Detected>` and `MAC advertisement route status: Not created (duplicate MAC suppression)`. A loop or two hosts using the same MAC address then can't keep the control plane churning.
* `auto-recovery-time` is in **minutes**, while `detection-window` is in seconds: with `auto-recovery-time 5`, the PE shows `Duplicate MAC auto recovery timer: 00:04:42` shortly after detection. Without `auto-recovery-time`, a suppressed MAC stays suppressed until it is cleared by hand.
* The defaults are 5 moves within 180 seconds, with no auto recovery.
* A MAC address of an all-active site is advertised by both PEs against the same ESI. Its source is the segment, not either PE, so traffic arriving through vR1 and then vR8 isn't a move. Only a change of segment, or of PE for a single-homed site, counts.

```
# vR1, vR8, vR2, vR7
set routing-instances C8-evpn protocols evpn duplicate-mac-detection detection-threshold 3
set routing-instances C8-evpn protocols evpn duplicate-mac-detection detection-window 60
set routing-instances C8-evpn protocols evpn duplicate-mac-detection auto-recovery-time 5
```

```
# vR1, vR7
set routing-instances C9-evpn protocols evpn duplicate-mac-detection detection-threshold 3
set routing-instances C9-evpn protocols evpn duplicate-mac-detection detection-window 60
set routing-instances C9-evpn protocols evpn duplicate-mac-detection auto-recovery-time 5
```

```
show evpn database state duplicate
show evpn database extensive
show evpn instance C8-evpn extensive | match Duplicate
clear evpn duplicate-mac-suppression
```

* `show evpn instance extensive` lists the threshold, window and auto-recovery time of the instance.
* `show evpn database state duplicate` lists the suppressed MAC addresses. It prints nothing while nothing is suppressed.
* Only the PE that sees the move that reaches the threshold suppresses the MAC. The other PEs keep it and show the move in its `Mobility history`.

**Testing it:** make two sites use the same MAC address, for example by setting `mac` on vCE9-2's ge-0/0/5 to vCE9-1's MAC address. Sending from both CEs is not enough: a PE that already has the MAC as a local entry only refreshes it, so the database records one move and then nothing. A move is a new local learn, so take turns, and clear the MAC table on the sending site's PE first:

```
# before each turn, on the PE(s) of the site about to send
clear evpn mac-table instance C9-evpn
# then on that site's CE
ping 192.168.100.254 count 3
```

The address doesn't need to answer: the CE broadcasts ARP from the duplicate MAC, which is enough to learn it. After three turns within 60 seconds, one PE lists the MAC in `show evpn database state duplicate`. To undo it, delete the `mac` statement on the CE, run `clear evpn duplicate-mac-suppression` on the PEs, and `clear arp` on the CEs.

## Final configuration

```
# vR1
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 esi 00:00:00:00:00:00:00:00:08:01
set interfaces ae0 esi all-active
set interfaces ae0 esi df-election-type preference value 100
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:08:01
set interfaces ae0 unit 800 encapsulation vlan-bridge
set interfaces ae0 unit 800 vlan-id 800
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set routing-instances C8-evpn instance-type evpn
set routing-instances C8-evpn vlan-id 800
set routing-instances C8-evpn interface ae0.800
set routing-instances C8-evpn route-distinguisher 172.16.0.1:800
set routing-instances C8-evpn vrf-target target:65000:800
set routing-instances C8-evpn protocols evpn duplicate-mac-detection detection-threshold 3
set routing-instances C8-evpn protocols evpn duplicate-mac-detection detection-window 60
set routing-instances C8-evpn protocols evpn duplicate-mac-detection auto-recovery-time 5
delete interfaces ge-0/0/6
set interfaces ge-0/0/6 flexible-vlan-tagging
set interfaces ge-0/0/6 encapsulation flexible-ethernet-services
set interfaces ge-0/0/6 unit 900 encapsulation vlan-bridge
set interfaces ge-0/0/6 unit 900 vlan-id 900
set routing-instances C9-evpn instance-type evpn
set routing-instances C9-evpn vlan-id 900
set routing-instances C9-evpn interface ge-0/0/6.900
set routing-instances C9-evpn route-distinguisher 172.16.0.1:900
set routing-instances C9-evpn vrf-target target:65000:900
set routing-instances C9-evpn protocols evpn
set routing-instances C9-evpn protocols evpn duplicate-mac-detection detection-threshold 3
set routing-instances C9-evpn protocols evpn duplicate-mac-detection detection-window 60
set routing-instances C9-evpn protocols evpn duplicate-mac-detection auto-recovery-time 5
```

```
# vR8
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 esi 00:00:00:00:00:00:00:00:08:01
set interfaces ae0 esi all-active
set interfaces ae0 esi df-election-type preference value 200
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:08:01
set interfaces ae0 unit 800 encapsulation vlan-bridge
set interfaces ae0 unit 800 vlan-id 800
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set routing-instances C8-evpn instance-type evpn
set routing-instances C8-evpn vlan-id 800
set routing-instances C8-evpn interface ae0.800
set routing-instances C8-evpn route-distinguisher 172.16.0.8:800
set routing-instances C8-evpn vrf-target target:65000:800
set routing-instances C8-evpn protocols evpn duplicate-mac-detection detection-threshold 3
set routing-instances C8-evpn protocols evpn duplicate-mac-detection detection-window 60
set routing-instances C8-evpn protocols evpn duplicate-mac-detection auto-recovery-time 5
```

```
# vR2
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 esi 00:00:00:00:00:00:00:00:08:02
set interfaces ae0 esi all-active
set interfaces ae0 esi df-election-type preference value 100
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:08:02
set interfaces ae0 unit 801 encapsulation vlan-bridge
set interfaces ae0 unit 801 vlan-id 801
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set routing-instances C8-evpn instance-type evpn
set routing-instances C8-evpn vlan-id 800
set routing-instances C8-evpn interface ae0.801
set routing-instances C8-evpn route-distinguisher 172.16.0.2:800
set routing-instances C8-evpn vrf-target target:65000:800
set routing-instances C8-evpn protocols evpn duplicate-mac-detection detection-threshold 3
set routing-instances C8-evpn protocols evpn duplicate-mac-detection detection-window 60
set routing-instances C8-evpn protocols evpn duplicate-mac-detection auto-recovery-time 5
```

```
# vR7
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 esi 00:00:00:00:00:00:00:00:08:02
set interfaces ae0 esi all-active
set interfaces ae0 esi df-election-type preference value 200
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:08:02
set interfaces ae0 unit 801 encapsulation vlan-bridge
set interfaces ae0 unit 801 vlan-id 801
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set routing-instances C8-evpn instance-type evpn
set routing-instances C8-evpn vlan-id 800
set routing-instances C8-evpn interface ae0.801
set routing-instances C8-evpn route-distinguisher 172.16.0.7:800
set routing-instances C8-evpn vrf-target target:65000:800
set routing-instances C8-evpn protocols evpn duplicate-mac-detection detection-threshold 3
set routing-instances C8-evpn protocols evpn duplicate-mac-detection detection-window 60
set routing-instances C8-evpn protocols evpn duplicate-mac-detection auto-recovery-time 5
delete interfaces ge-0/0/6
set interfaces ge-0/0/6 flexible-vlan-tagging
set interfaces ge-0/0/6 encapsulation flexible-ethernet-services
set interfaces ge-0/0/6 unit 900 encapsulation vlan-bridge
set interfaces ge-0/0/6 unit 900 vlan-id 900
set routing-instances C9-evpn instance-type evpn
set routing-instances C9-evpn vlan-id 900
set routing-instances C9-evpn interface ge-0/0/6.900
set routing-instances C9-evpn route-distinguisher 172.16.0.7:900
set routing-instances C9-evpn vrf-target target:65000:900
set routing-instances C9-evpn protocols evpn
set routing-instances C9-evpn protocols evpn duplicate-mac-detection detection-threshold 3
set routing-instances C9-evpn protocols evpn duplicate-mac-detection detection-window 60
set routing-instances C9-evpn protocols evpn duplicate-mac-detection auto-recovery-time 5
```

```
# vRR
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.1 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.2 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.7 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.8 family evpn signaling
```
