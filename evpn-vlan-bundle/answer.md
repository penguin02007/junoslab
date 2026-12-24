# EVPN Port-Based VLAN Bundle Service - Answer Key

| PE  | Loopback   | Site            | ESI                           | LACP system ID    | RD              |
|-----|------------|-----------------|-------------------------------|-------------------|-----------------|
| vR1 | 172.16.0.1 | S1 (tagged)     | 00:00:00:00:00:00:00:00:11:01 | 00:00:00:00:11:01 | 172.16.0.1:1100 |
| vR8 | 172.16.0.8 | S1 (tagged)     | 00:00:00:00:00:00:00:00:11:01 | 00:00:00:00:11:01 | 172.16.0.8:1100 |
| vR2 | 172.16.0.2 | S2 (untagged)   | 00:00:00:00:00:00:00:00:11:02 | 00:00:00:00:11:02 | 172.16.0.2:1100 |
| vR7 | 172.16.0.7 | S2 (untagged)   | 00:00:00:00:00:00:00:00:11:02 | 00:00:00:00:11:02 | 172.16.0.7:1100 |

`C11-evpn` uses `target:65000:1100`. The ESI and LACP system ID values are examples: any value works if both PEs of a site use the same one and the two sites differ.

> [!NOTE]
> Validated on 2026-12-24 with netlab 26.09 and vJunos-router 23.4R2-S2.1: every configuration in this key was committed on a live lab, `grade.py` passed all checks, and the outputs below were observed. Labels, MACs and timers will differ in your lab.

## Task 1: Verify underlay

```
show ospf neighbor
show ldp session
show route table inet.3 protocol ldp
```

* Every core link has an OSPF adjacency in state `Full`: three on vR1 and vR2, two on vR7, vR8 and vRR.
* Each PE has `[LDP/9]` routes in `inet.3` to the other three PE loopbacks, and vRR has routes to all four. OSPF provides the paths, and LDP the labels that EVPN uses to reach the other PEs.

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

`show bgp neighbor 172.16.0.10 | match NLRI` lists `inet-unicast evpn`.

## Task 3: All-active multihoming

Both PEs of a site present the same LACP system ID, so the CE forms one bundle across them, and the same ESI, so EVPN treats the two links as one segment. `esi all-active` lets both forward unicast.

A port-based service attaches the whole physical interface, so `ae0` gets `encapsulation ethernet-bridge` and one logical unit, `unit 0` with `family bridge`, instead of a unit per VLAN. netlab created `unit 0` and an `mtu` on ge-0/0/5, which a LAG member can't have, so the port is cleared first.

```
# vR1, vR8 - site 1
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 encapsulation ethernet-bridge
set interfaces ae0 esi 00:00:00:00:00:00:00:00:11:01
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:11:01
set interfaces ae0 unit 0 family bridge
```

```
# vR2, vR7 - site 2
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 encapsulation ethernet-bridge
set interfaces ae0 esi 00:00:00:00:00:00:00:00:11:02
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:11:02
set interfaces ae0 unit 0 family bridge
```

```
show lacp interfaces ae0
```

* On each PE, ge-0/0/5 is `Collecting distributing` in `ae0`.
* On each CE, `show lacp interfaces ae0` shows both ge-0/0/5 and ge-0/0/6 `Collecting distributing`.

## Task 4: Port-based instance `C11-evpn`

* `instance-type evpn` without a `vlan-id` is a VLAN bundle: the instance has one bridge domain and doesn't look at the VLAN tag. With the whole port attached, it is the port-based form, and every frame on the port, tagged or untagged, belongs to the same domain.
* `show evpn instance C11-evpn extensive` shows `Service interface type: VLAN-bundle service interface`, and one bridge domain with VLAN `None`.
* `protocols evpn interface` lists the ESI interface.

```
# vR1 - 172.16.0.1
set routing-instances C11-evpn instance-type evpn
set routing-instances C11-evpn interface ae0.0
set routing-instances C11-evpn route-distinguisher 172.16.0.1:1100
set routing-instances C11-evpn vrf-target target:65000:1100
set routing-instances C11-evpn protocols evpn interface ae0.0
```

The other PEs use the same lines, with their own loopback in the route distinguisher (see the final configuration).

```
# vCE11-1
ping 10.11.0.2 count 3
```

The ping between the untagged addresses succeeds. vCE11-1's native VLAN sends untagged frames, and vCE11-2 sends untagged frames, so both ends see the same frames.

## Task 5: Tag transparency

```
# vCE11-1
ping 10.11.1.2 count 3
```

```
# vRR
show route table bgp.evpn.0 match-prefix 2:*
```

* The ping fails. The PEs don't drop it: the ARP request leaves vCE11-1 tagged with VLAN 1101, crosses the core in `C11-evpn` unchanged, and reaches vCE11-2 still tagged. vCE11-2 has no unit for VLAN 1101, so it discards the frame, and nobody answers.
* vRR has Type 2 routes from site 1 such as `2:172.16.0.1:1100::0::<vCE11-1 MAC>::10.11.1.1/304` and `::10.11.2.1/304`. vR1 snooped these addresses from the tagged ARP requests and advertised them in the one bridge domain, with Ethernet tag 0. That shows the tagged frames went into the same service as the untagged ones.
* The service carries frames as they are: it has no VLAN ID of its own, so it has nothing to translate VLAN 1101 into. To take part in VLAN 1101, a site has to send and receive VLAN 1101 tagged. To join it untagged, the site needs a service that maps a VLAN to its port, such as a VLAN-based or VLAN-aware instance.

## Task 6: EVPN state

```
# vR1, vR2
show evpn instance C11-evpn extensive
show evpn database instance C11-evpn
show route table bgp.evpn.0
```

**Ethernet tag:** every Type 1, 2 and 3 route carries Ethernet tag 0, for example `3:172.16.0.1:1100::0::172.16.0.1/248`. A bundle has one bridge domain for all VLANs, so there is no VLAN to name in the route.

**Type 3 routes:** each PE sends exactly one, and would still send one with ten VLANs on the port. Compare the VLAN-aware service, which sends one per VLAN.

**One MAC table:** the instance has one bridge domain, so a MAC address is learned once for all VLANs. vCE11-1 sends every VLAN from the same `ae0` MAC, which is fine: it is the same host on the same segment. Two different hosts in different VLANs using the same MAC address at different sites would look like one host moving between sites, and the service would break for both.

**MAC learning:** on vR1, vCE11-2's MAC has the active source `00:00:00:00:00:00:00:00:11:02`, the ESI of site 2, and vR2 has vCE11-1's MAC against `::11:01`.

**Designated forwarder:** with the default election, the PEs of a segment are ordered by address, and the VLAN modulo the number of PEs picks one. The bundle has no VLAN, so the value is 0 and the lowest address wins: vR1 for site 1 with vR8 as backup, and vR2 for site 2 with vR7 as backup.

**Adding a VLAN:**

| Service | To add a VLAN |
|---------|---------------|
| VLAN-based | A new EVPN instance with its own RD and RT on every PE |
| VLAN-aware | A new bridge domain and VLAN in the existing instance |
| Port-based bundle | Nothing on the PE: the CE just sends the new VLAN |

## Task 7: Link failure

```
# vR1
set interfaces ge-0/0/5 disable
commit
```

* vCE11-1 keeps reaching vCE11-2 through vR8. LACP on vCE11-1 removes ge-0/0/5 from the bundle.
* vR8 becomes the designated forwarder for site 1, as the only PE left on the segment.
* vR1 has no attachment circuit left in `C11-evpn`, so it withdraws every C11 route it originated. On vR2, `show route table bgp.evpn.0 | match "^[1-4]:172.16.0.1:"` returns nothing.

```
# vR1
delete interfaces ge-0/0/5 disable
commit
```

Within a minute of the link coming back, vR1 is the designated forwarder for site 1 again.

## Final configuration

```
# vR1
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 encapsulation ethernet-bridge
set interfaces ae0 esi 00:00:00:00:00:00:00:00:11:01
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:11:01
set interfaces ae0 unit 0 family bridge
set routing-instances C11-evpn instance-type evpn
set routing-instances C11-evpn interface ae0.0
set routing-instances C11-evpn route-distinguisher 172.16.0.1:1100
set routing-instances C11-evpn vrf-target target:65000:1100
set routing-instances C11-evpn protocols evpn interface ae0.0
```

```
# vR8
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 encapsulation ethernet-bridge
set interfaces ae0 esi 00:00:00:00:00:00:00:00:11:01
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:11:01
set interfaces ae0 unit 0 family bridge
set routing-instances C11-evpn instance-type evpn
set routing-instances C11-evpn interface ae0.0
set routing-instances C11-evpn route-distinguisher 172.16.0.8:1100
set routing-instances C11-evpn vrf-target target:65000:1100
set routing-instances C11-evpn protocols evpn interface ae0.0
```

```
# vR2
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 encapsulation ethernet-bridge
set interfaces ae0 esi 00:00:00:00:00:00:00:00:11:02
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:11:02
set interfaces ae0 unit 0 family bridge
set routing-instances C11-evpn instance-type evpn
set routing-instances C11-evpn interface ae0.0
set routing-instances C11-evpn route-distinguisher 172.16.0.2:1100
set routing-instances C11-evpn vrf-target target:65000:1100
set routing-instances C11-evpn protocols evpn interface ae0.0
```

```
# vR7
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 encapsulation ethernet-bridge
set interfaces ae0 esi 00:00:00:00:00:00:00:00:11:02
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:11:02
set interfaces ae0 unit 0 family bridge
set routing-instances C11-evpn instance-type evpn
set routing-instances C11-evpn interface ae0.0
set routing-instances C11-evpn route-distinguisher 172.16.0.7:1100
set routing-instances C11-evpn vrf-target target:65000:1100
set routing-instances C11-evpn protocols evpn interface ae0.0
```

```
# vRR
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.1 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.2 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.7 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.8 family evpn signaling
```
