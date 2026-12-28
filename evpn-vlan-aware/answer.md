# EVPN VLAN-Aware Bundle Service - Answer Key

| PE  | Loopback   | Segment                     | LAG | ESI                           | LACP system ID    | Port mode          | RD              |
|-----|------------|-----------------------------|-----|-------------------------------|-------------------|--------------------|-----------------|
| vR1 | 172.16.0.1 | S1, vCE10-1 (native 1001)   | ae0 | 00:00:00:00:00:00:00:00:10:01 | 00:00:00:00:10:01 | trunk 1001-1002, native 1001 | 172.16.0.1:1000 |
| vR8 | 172.16.0.8 | S1, vCE10-1 (native 1001)   | ae0 | 00:00:00:00:00:00:00:00:10:01 | 00:00:00:00:10:01 | trunk 1001-1002, native 1001 | 172.16.0.8:1000 |
| vR2 | 172.16.0.2 | S2, vCE10-2a (untagged)     | ae0 | 00:00:00:00:00:00:00:00:10:02 | 00:00:00:00:10:02 | access VLAN 1001   | 172.16.0.2:1000 |
| vR2 | 172.16.0.2 | S2, vCE10-2b (untagged)     | ae1 | 00:00:00:00:00:00:00:00:10:03 | 00:00:00:00:10:03 | access VLAN 1002   |                 |
| vR7 | 172.16.0.7 | S2, vCE10-2a (untagged)     | ae0 | 00:00:00:00:00:00:00:00:10:02 | 00:00:00:00:10:02 | access VLAN 1001   | 172.16.0.7:1000 |
| vR7 | 172.16.0.7 | S2, vCE10-2b (untagged)     | ae1 | 00:00:00:00:00:00:00:00:10:03 | 00:00:00:00:10:03 | access VLAN 1002   |                 |

`C10-vs` uses `target:65000:1000`. The ESI and LACP system ID values and the LAG and bridge-domain names are examples: any value works if both PEs of a segment use the same one and the three segments differ.

> [!NOTE]
> Validated on 2026-12-24 with netlab 26.09 and vJunos-router 23.4R2-S2.1: every configuration in this key, including the VXLAN task, was committed on a live lab, `grade.py` passed all checks, and the outputs below were observed. Site 1's untagged VLAN 1001 and the CE loopbacks were added and validated on 2026-12-28. Labels, MACs and timers will differ in your lab.

## Task 1: Verify underlay

```
show ospf neighbor
show route table inet.3 protocol ldp
```

* Every core link has an OSPF adjacency in state `Full`: three on vR1 and vR2, two on vR7, vR8 and vRR.
* Each PE has `[LDP/9]` routes in `inet.3` to the other three PE loopbacks, and vRR has routes to all four.

## Task 2: BGP EVPN signaling

A family on a neighbor replaces every family from the group, and netlab puts `family inet unicast` on each neighbor, so `family evpn signaling` goes on the neighbor too.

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

## Task 3: Three Ethernet segments

Each CE bundle is its own Ethernet segment, with its own ESI and LACP system ID on both of its PEs. vR2 and vR7 have two segments each, so they need two LAGs, `ae0` for vCE10-2a and `ae1` for vCE10-2b, and `device-count 2`.

The port mode is part of the attachment circuit. The site 1 LAG is a trunk for both VLANs, and `native-vlan-id 1001` puts vCE10-1's untagged frames in VLAN 1001 and sends VLAN 1001 back to it untagged. The native VLAN lives on the physical interface and needs `flexible-vlan-tagging`, and `encapsulation ethernet-bridge` is refused on a tagged interface (`ethernet encapsulation not allowed on tagged interfaces`). Each site 2 LAG is an access port in one VLAN, which takes and sends untagged frames. netlab created `unit 0` and an `mtu` on the CE-facing ports, which a LAG member can't have, so the ports are cleared first.

```
# vR1, vR8 - site 1
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 esi 00:00:00:00:00:00:00:00:10:01
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:10:01
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 native-vlan-id 1001
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 unit 0 family bridge interface-mode trunk
set interfaces ae0 unit 0 family bridge vlan-id-list 1001-1002
```

```
# vR2, vR7 - site 2
set chassis aggregated-devices ethernet device-count 2
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 esi 00:00:00:00:00:00:00:00:10:02
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:10:02
set interfaces ae0 unit 0 family bridge interface-mode access
set interfaces ae0 unit 0 family bridge vlan-id 1001
delete interfaces ge-0/0/6
set interfaces ge-0/0/6 gigether-options 802.3ad ae1
set interfaces ae1 esi 00:00:00:00:00:00:00:00:10:03
set interfaces ae1 esi all-active
set interfaces ae1 aggregated-ether-options lacp active
set interfaces ae1 aggregated-ether-options lacp system-id 00:00:00:00:10:03
set interfaces ae1 unit 0 family bridge interface-mode access
set interfaces ae1 unit 0 family bridge vlan-id 1002
```

```
show lacp interfaces
```

Every PE member is `Collecting distributing`, and each C10 CE has both uplinks in `ae0`.

## Task 4: VLAN-aware instance `C10-vs`

* `instance-type virtual-switch` holds several bridge domains in one EVPN instance: one RD, one route target, one set of Ethernet segments for all of C10's VLANs.
* Each bridge domain has a `vlan-id`, the normalized VLAN of the service, and `extended-vlan-list` tells EVPN which of them to extend over the core.
* The attachment circuits only need to land in the right bridge domain: the site 1 trunk lands in both, with untagged frames in VLAN 1001 through the native VLAN, and each site 2 access port in one. Once a frame is in a bridge domain, `C10-vs` doesn't care whether it arrived tagged. Untagged traffic from both CEs ends up in bridge domain `bd1001`.

```
# vR1 - 172.16.0.1
set routing-instances C10-vs instance-type virtual-switch
set routing-instances C10-vs interface ae0.0
set routing-instances C10-vs route-distinguisher 172.16.0.1:1000
set routing-instances C10-vs vrf-target target:65000:1000
set routing-instances C10-vs protocols evpn extended-vlan-list 1001-1002
set routing-instances C10-vs bridge-domains bd1001 vlan-id 1001
set routing-instances C10-vs bridge-domains bd1002 vlan-id 1002
```

```
# vR2 - 172.16.0.2
set routing-instances C10-vs instance-type virtual-switch
set routing-instances C10-vs interface ae0.0
set routing-instances C10-vs interface ae1.0
set routing-instances C10-vs route-distinguisher 172.16.0.2:1000
set routing-instances C10-vs vrf-target target:65000:1000
set routing-instances C10-vs protocols evpn extended-vlan-list 1001-1002
set routing-instances C10-vs bridge-domains bd1001 vlan-id 1001
set routing-instances C10-vs bridge-domains bd1002 vlan-id 1002
```

vR8 uses vR1's lines, and vR7 vR2's lines, with their own loopback in the route distinguisher (see the final configuration).

```
# vCE10-1
ping 10.10.1.2 count 3
ping 10.10.2.2 count 3
ping 10.10.255.2 source 10.10.255.1 count 3
```

All three pings succeed: VLAN 1001 untagged at both ends, VLAN 1002 tagged at site 1 and untagged at site 2, and loopback to loopback over the untagged VLAN 1001. Without `native-vlan-id` on vR1 and vR8, the VLAN 1001 and loopback pings fail and VLAN 1002 still works. `show evpn instance C10-vs extensive` shows two bridge domains, VLAN 1001 and VLAN 1002.

## Task 5: Tagged and untagged sites

```
# vRR
show route table bgp.evpn.0 match-prefix 2:*
# vR1
show evpn database instance C10-vs
```

* The Type 2 routes for vCE10-2a carry Ethernet tag 1001, for example `2:172.16.0.2:1000::1001::<vCE10-2a MAC>::10.10.1.2/304`, and those for vCE10-2b carry 1002. The tag isn't taken from the frame, which has none: it is the VLAN of the bridge domain that the access port belongs to. vCE10-1 sends VLAN 1001 untagged too, and its routes carry 1001 all the same, taken from the native VLAN. vCE10-1's MAC appears twice, once with 1001 and once with 1002, because it sends in both VLANs from the same `ae0` MAC, and each bridge domain learns it separately.
* VLAN 1001 frames cross the core without an 802.1Q tag: the MPLS label identifies the instance, and the PE maps the frame to `bd1001`. On the way out, vR2 or vR7 sends it to vCE10-2a untagged through the access port, and vR1 or vR8 sends VLAN 1001 to vCE10-1 untagged through the native VLAN. The loopback traffic is routed by the CEs over VLAN 1001, so in EVPN it is the same CE MACs and the same routes as the VLAN 1001 ping.
* On vR1, `show evpn database` lists vCE10-2a only under VLAN 1001, from ESI `::10:02`, and vCE10-2b only under VLAN 1002, from ESI `::10:03`. The two bridge domains have separate MAC tables (`show bridge mac-table instance C10-vs`), so C10 carries no traffic between them. Routing between them would need an IRB or a router, which this lab doesn't have.
* **VLAN 1003:** site 1 adds 1003 to its trunk's `vlan-id-list` (only one VLAN can be the native one), and every PE adds a bridge domain and the VLAN to `extended-vlan-list`. Site 2 needs a new untagged host, so a new LAG, a new Ethernet segment with its own ESI, and an access port in VLAN 1003.

## Task 6: EVPN state

```
# vR1, vR2
show evpn instance C10-vs extensive
show route table bgp.evpn.0
```

**Type 3:** each PE sends one per VLAN, for example `3:172.16.0.1:1000::1001::172.16.0.1/248` and `::1002::`. In the VLAN-based service each instance carried one VLAN and sent one Type 3 route with that VLAN. Here one instance sends one per VLAN.

**Type 1:** each PE sends a per-ESI route (`1:172.16.0.1:0::1001::FFFF:FFFF/192`, where `1001` is the short form of ESI `::10:01`) and a per-EVI route (`1:172.16.0.1:1000::1001::0/192`) for each of its segments. The per-EVI route carries Ethernet tag 0 on Junos, so there is one per segment and instance, not one per VLAN. vR2 and vR7 send both kinds for both of their segments.

**Designated forwarder:** with the default election, the PEs of a segment are ordered by address, and a VLAN of the segment modulo the number of PEs picks the DF.

| Segment | VLAN | VLAN mod 2 | DF | Backup |
|---------|------|------------|----|--------|
| S1 `::10:01` | 1001 (lowest of 1001-1002) | 1 | vR8 | vR1 |
| S2 `::10:02` | 1001 | 1 | vR7 | vR2 |
| S2 `::10:03` | 1002 | 0 | vR2 | vR7 |

vR2 and vR7 elect different PEs for their two segments because each segment carries a different VLAN, which spreads the BUM forwarding over both PEs.

**Bridge domains:** two, each with its own MAC table. `show evpn instance extensive` lists both under `Number of bridge domains: 2`.

## Task 7: Link failure

```
# vR7
set interfaces ge-0/0/5 disable
commit
```

* vCE10-2a keeps reaching vCE10-1 through vR2, and vCE10-2b isn't affected.
* vR2 becomes the DF for segment `::10:02`, as the only PE left on it. Segment `::10:03` keeps vR2 as DF.
* vR7 withdraws only what belonged to the failed segment: the Type 1 and Type 4 routes for `::10:02`, the Type 2 routes for vCE10-2a's MAC, and its Type 3 route for VLAN 1001, because it has no VLAN 1001 port left. It keeps its Type 1, Type 4, Type 2 and VLAN 1002 Type 3 routes for segment `::10:03`.

```
# vR7
delete interfaces ge-0/0/5 disable
commit
```

Within a minute of the link coming back, vR7 is the DF for `::10:02` again.

## Task 8: EVPN over VXLAN (optional)

* VXLAN puts the Ethernet frame in UDP and IP between the loopbacks of the PEs. It needs IP reachability between the loopbacks, from OSPF, but no LDP labels.
* The instance stays a `virtual-switch`. `vtep-source-interface lo0.0` makes the loopback the tunnel endpoint, the bridge domain gets `vxlan vni`, and `protocols evpn encapsulation vxlan` with `extended-vni-list` tells EVPN to use VXLAN for that VNI. The C12 instance runs next to the MPLS instances on the same PEs.

```
# vR1
delete interfaces ge-0/0/6
set interfaces ge-0/0/6 unit 0 family bridge interface-mode access
set interfaces ge-0/0/6 unit 0 family bridge vlan-id 1200
set routing-instances C12-vxlan instance-type virtual-switch
set routing-instances C12-vxlan vtep-source-interface lo0.0
set routing-instances C12-vxlan interface ge-0/0/6.0
set routing-instances C12-vxlan route-distinguisher 172.16.0.1:1200
set routing-instances C12-vxlan vrf-target target:65000:1200
set routing-instances C12-vxlan protocols evpn encapsulation vxlan
set routing-instances C12-vxlan protocols evpn extended-vni-list 11200
set routing-instances C12-vxlan bridge-domains bd1200 vlan-id 1200
set routing-instances C12-vxlan bridge-domains bd1200 vxlan vni 11200
```

```
# vR2
delete interfaces ge-0/0/7
set interfaces ge-0/0/7 unit 0 family bridge interface-mode access
set interfaces ge-0/0/7 unit 0 family bridge vlan-id 1200
set routing-instances C12-vxlan instance-type virtual-switch
set routing-instances C12-vxlan vtep-source-interface lo0.0
set routing-instances C12-vxlan interface ge-0/0/7.0
set routing-instances C12-vxlan route-distinguisher 172.16.0.2:1200
set routing-instances C12-vxlan vrf-target target:65000:1200
set routing-instances C12-vxlan protocols evpn encapsulation vxlan
set routing-instances C12-vxlan protocols evpn extended-vni-list 11200
set routing-instances C12-vxlan bridge-domains bd1200 vlan-id 1200
set routing-instances C12-vxlan bridge-domains bd1200 vxlan vni 11200
```

```
# vR1
show evpn instance C12-vxlan extensive
show l2-learning vxlan-tunnel-end-point remote
# vRR
show route table bgp.evpn.0 match-prefix 3:*:1200* extensive
```

* vR1 lists `172.16.0.2` as a remote VTEP for VNI 11200, and the instance shows `Encapsulation type: VXLAN`.
* The Type 3 route is `3:172.16.0.1:1200::11200::172.16.0.1/248`: the VNI takes the place of the Ethernet tag. It also carries the community `encapsulation:vxlan`, and a PMSI attribute of type `INGRESS-REPLICATION` with `Label 11200`, the VNI in the label field. A PE learns its remote VTEPs from these Type 3 routes.
* vCE12-1 and vCE12-2 ping each other.
* **MTU:** the core links have an IP MTU of 1500. VXLAN adds 50 bytes (outer Ethernet 14, IP 20, UDP 8, VXLAN 8), so the largest ping from vCE12-1 with `do-not-fragment` is `size 1422`: 1422 + 28 = 1450 bytes of IP, plus 50 = 1500. Over MPLS, vCE10-1's largest is `size 1442`. A real VXLAN core runs with a larger MTU.

## Final configuration

```
# vR1
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 esi 00:00:00:00:00:00:00:00:10:01
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:10:01
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 native-vlan-id 1001
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 unit 0 family bridge interface-mode trunk
set interfaces ae0 unit 0 family bridge vlan-id-list 1001-1002
set routing-instances C10-vs instance-type virtual-switch
set routing-instances C10-vs interface ae0.0
set routing-instances C10-vs route-distinguisher 172.16.0.1:1000
set routing-instances C10-vs vrf-target target:65000:1000
set routing-instances C10-vs protocols evpn extended-vlan-list 1001-1002
set routing-instances C10-vs bridge-domains bd1001 vlan-id 1001
set routing-instances C10-vs bridge-domains bd1002 vlan-id 1002
```

```
# vR8
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 esi 00:00:00:00:00:00:00:00:10:01
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:10:01
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 native-vlan-id 1001
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 unit 0 family bridge interface-mode trunk
set interfaces ae0 unit 0 family bridge vlan-id-list 1001-1002
set routing-instances C10-vs instance-type virtual-switch
set routing-instances C10-vs interface ae0.0
set routing-instances C10-vs route-distinguisher 172.16.0.8:1000
set routing-instances C10-vs vrf-target target:65000:1000
set routing-instances C10-vs protocols evpn extended-vlan-list 1001-1002
set routing-instances C10-vs bridge-domains bd1001 vlan-id 1001
set routing-instances C10-vs bridge-domains bd1002 vlan-id 1002
```

```
# vR2
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set chassis aggregated-devices ethernet device-count 2
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 esi 00:00:00:00:00:00:00:00:10:02
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:10:02
set interfaces ae0 unit 0 family bridge interface-mode access
set interfaces ae0 unit 0 family bridge vlan-id 1001
delete interfaces ge-0/0/6
set interfaces ge-0/0/6 gigether-options 802.3ad ae1
set interfaces ae1 esi 00:00:00:00:00:00:00:00:10:03
set interfaces ae1 esi all-active
set interfaces ae1 aggregated-ether-options lacp active
set interfaces ae1 aggregated-ether-options lacp system-id 00:00:00:00:10:03
set interfaces ae1 unit 0 family bridge interface-mode access
set interfaces ae1 unit 0 family bridge vlan-id 1002
set routing-instances C10-vs instance-type virtual-switch
set routing-instances C10-vs interface ae0.0
set routing-instances C10-vs interface ae1.0
set routing-instances C10-vs route-distinguisher 172.16.0.2:1000
set routing-instances C10-vs vrf-target target:65000:1000
set routing-instances C10-vs protocols evpn extended-vlan-list 1001-1002
set routing-instances C10-vs bridge-domains bd1001 vlan-id 1001
set routing-instances C10-vs bridge-domains bd1002 vlan-id 1002
```

```
# vR7
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set chassis aggregated-devices ethernet device-count 2
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 esi 00:00:00:00:00:00:00:00:10:02
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:10:02
set interfaces ae0 unit 0 family bridge interface-mode access
set interfaces ae0 unit 0 family bridge vlan-id 1001
delete interfaces ge-0/0/6
set interfaces ge-0/0/6 gigether-options 802.3ad ae1
set interfaces ae1 esi 00:00:00:00:00:00:00:00:10:03
set interfaces ae1 esi all-active
set interfaces ae1 aggregated-ether-options lacp active
set interfaces ae1 aggregated-ether-options lacp system-id 00:00:00:00:10:03
set interfaces ae1 unit 0 family bridge interface-mode access
set interfaces ae1 unit 0 family bridge vlan-id 1002
set routing-instances C10-vs instance-type virtual-switch
set routing-instances C10-vs interface ae0.0
set routing-instances C10-vs interface ae1.0
set routing-instances C10-vs route-distinguisher 172.16.0.7:1000
set routing-instances C10-vs vrf-target target:65000:1000
set routing-instances C10-vs protocols evpn extended-vlan-list 1001-1002
set routing-instances C10-vs bridge-domains bd1001 vlan-id 1001
set routing-instances C10-vs bridge-domains bd1002 vlan-id 1002
```

```
# vRR
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.1 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.2 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.7 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.8 family evpn signaling
```

Optional Task 8:

```
# vR1
delete interfaces ge-0/0/6
set interfaces ge-0/0/6 unit 0 family bridge interface-mode access
set interfaces ge-0/0/6 unit 0 family bridge vlan-id 1200
set routing-instances C12-vxlan instance-type virtual-switch
set routing-instances C12-vxlan vtep-source-interface lo0.0
set routing-instances C12-vxlan interface ge-0/0/6.0
set routing-instances C12-vxlan route-distinguisher 172.16.0.1:1200
set routing-instances C12-vxlan vrf-target target:65000:1200
set routing-instances C12-vxlan protocols evpn encapsulation vxlan
set routing-instances C12-vxlan protocols evpn extended-vni-list 11200
set routing-instances C12-vxlan bridge-domains bd1200 vlan-id 1200
set routing-instances C12-vxlan bridge-domains bd1200 vxlan vni 11200
```

```
# vR2
delete interfaces ge-0/0/7
set interfaces ge-0/0/7 unit 0 family bridge interface-mode access
set interfaces ge-0/0/7 unit 0 family bridge vlan-id 1200
set routing-instances C12-vxlan instance-type virtual-switch
set routing-instances C12-vxlan vtep-source-interface lo0.0
set routing-instances C12-vxlan interface ge-0/0/7.0
set routing-instances C12-vxlan route-distinguisher 172.16.0.2:1200
set routing-instances C12-vxlan vrf-target target:65000:1200
set routing-instances C12-vxlan protocols evpn encapsulation vxlan
set routing-instances C12-vxlan protocols evpn extended-vni-list 11200
set routing-instances C12-vxlan bridge-domains bd1200 vlan-id 1200
set routing-instances C12-vxlan bridge-domains bd1200 vxlan vni 11200
```
