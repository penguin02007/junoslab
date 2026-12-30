# EVPN Port-Based VLAN Bundle Service - Answer Key

| PE  | Loopback   | Site            | ESI                           | LACP system ID    | RD              |
|-----|------------|-----------------|-------------------------------|-------------------|-----------------|
| vR1 | 172.16.0.1 | S1              | 00:00:00:00:00:00:00:00:11:01 | 00:00:00:00:11:01 | 172.16.0.1:1100 |
| vR8 | 172.16.0.8 | S1              | 00:00:00:00:00:00:00:00:11:01 | 00:00:00:00:11:01 | 172.16.0.8:1100 |
| vR2 | 172.16.0.2 | S2              | 00:00:00:00:00:00:00:00:11:02 | 00:00:00:00:11:02 | 172.16.0.2:1100 |
| vR7 | 172.16.0.7 | S2              | 00:00:00:00:00:00:00:00:11:02 | 00:00:00:00:11:02 | 172.16.0.7:1100 |

`C11-evpn` uses `target:65000:1100`. The ESI and LACP system ID values are examples: any value works if both PEs of a site use the same one and the two sites differ.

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

Both PEs of a site present the same LACP system ID, so CE forms one bundle across them, and the same ESI, so EVPN treats the two links as one segment with `esi all-active`.

A port-based service attaches the whole physical interface, so `ae0` gets `encapsulation ethernet-bridge` and one logical unit, `unit 0` with `family bridge`, instead of a unit per VLAN.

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

An evpn instance without a vlan-id has a single bridge domain and doesn't look at the VLAN tag. It is also known as the port-based form, and every frame on the port, tagged or untagged, belongs to the same domain.

To verify, run `show evpn instance extensive` and check for Service interface type and it should be listing `VLAN-bundle service interface`.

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

The ping between the untagged addresses succeeds. Both CEs send their native VLAN untagged, so both ends see the same frames.

## Task 5: Tag transparency

The ping succeeds with no VLAN configuration on any PE.

The PE never looks at the tag: the frame leaves vCE11-1 tagged with VLAN 1101, crosses the core unchanged, and reaches vCE11-2 still tagged, where `ae0.1101` accepts it. The tag only has to match between the two CEs.

```
# vCE11-1
ping 10.11.1.2 count 3
ping 10.11.2.2 count 3
```

```
# vRR
show route table bgp.evpn.0 match-prefix 2:*
```

```
# vR1
show evpn database instance C11-evpn
```

* vRR has Type 2 routes for all six addresses, all with Ethernet tag 0. Site 1's come from vR1 or vR8, site 2's from vR2 or vR7. A Type 2 route only lives as long as the MAC is in the PE's table: after about five minutes without traffic (the default MAC aging time is 300 seconds) the PE ages the MAC out and withdraws its routes, so ping again before you look:

  ```
  2:172.16.0.1:1100::0::<vCE11-1 MAC>::10.11.0.1/304 MAC/IP
  2:172.16.0.1:1100::0::<vCE11-1 MAC>::10.11.1.1/304 MAC/IP
  2:172.16.0.1:1100::0::<vCE11-1 MAC>::10.11.2.1/304 MAC/IP
  2:172.16.0.2:1100::0::<vCE11-2 MAC>::10.11.0.2/304 MAC/IP
  2:172.16.0.2:1100::0::<vCE11-2 MAC>::10.11.1.2/304 MAC/IP
  2:172.16.0.2:1100::0::<vCE11-2 MAC>::10.11.2.2/304 MAC/IP
  ```

  The PEs snoop the addresses from the ARP packets, tagged or not. The routes carry no VLAN, so nothing in them says that 10.11.1.2 lives in VLAN 1101.
* vR1 has one MAC entry for vCE11-2, with all three addresses on it. vCE11-2 uses the same `ae0` MAC in every VLAN, and the instance has one bridge domain, so the three VLANs share one MAC table.
* The service carries frames as they are: it has no VLAN ID of its own, so it has nothing to translate VLAN 1101 into. Both sites must use the same tag for the same VLAN. If one site needed VLAN 1101 untagged, or as another VLAN, it would need a service that maps a VLAN to its port, such as a VLAN-based or VLAN-aware instance.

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

**Designated forwarder:** with the default election, the PEs of a segment are ordered by address, and the VLAN modulo the number of PEs picks one. The bundle has no VLAN, so the value is 0 and the lowest address wins: vR1 for site 1 with vR8 as backup, and vR2 for site 2 with vR7 as backup. Task 7 changes this with preference-based election.

**Adding a VLAN:**

| Service | To add a VLAN |
|---------|---------------|
| VLAN-based | A new EVPN instance with its own RD and RT on every PE |
| VLAN-aware | A new bridge domain and VLAN in the existing instance |
| Port-based bundle | Nothing on the PE: the CE just sends the new VLAN |

## Task 7: Designated forwarder

With preference-based election, the PE with the highest preference on a segment is the DF. vR8 and vR7 get the higher value, and vR1 and vR2 the lower one. The values are examples: any pair works as long as the primary's is higher.

```
# vR8, vR7 - primary
set interfaces ae0 esi df-election-type preference value 200
```

```
# vR1, vR2 - backup
set interfaces ae0 esi df-election-type preference value 100
```

```
# vR1, vR8 (site 1) and vR2, vR7 (site 2)
show evpn instance C11-evpn extensive | find "ESI: "
show route table bgp.evpn.0 match-prefix 4:* extensive | match "^4:|DF election"
```

* For the local ESI, `DF Election Algorithm` shows preference-based election, `Designated forwarder` is 172.16.0.8 for site 1 and 172.16.0.7 for site 2, and `Backup forwarder` is 172.16.0.1 and 172.16.0.2. Both PEs of a segment must show the same DF.
* Each PE advertises its election type and preference in the DF Election extended community of its Type 4 route (`DF election:preference(0x2):200`). That is how the PEs of a segment learn each other's value.
* The election type belongs to the segment. If only one PE of a segment is set to preference, the two PEs run different algorithms and may elect different DFs.
* vCE11-1 and vCE11-2 still reach each other. With all-active multihoming, both PEs forward unicast; the DF role only decides which PE sends BUM traffic to the CE.

### Link failure

```
# vR8
set interfaces ge-0/0/5 disable
commit
```

```
# vR1, vR2
show evpn instance C11-evpn extensive | find "ESI: "
show route table bgp.evpn.0 | match "^[1-4]:172.16.0.8:"
```

* vCE11-1 keeps reaching vCE11-2 through vR1. LACP on vCE11-1 removes ge-0/0/6 from the bundle.
* vR1 becomes the DF for site 1, because it is the only PE left on the segment, despite its lower preference.
* vR8 has no attachment circuit left in `C11-evpn`, so it withdraws every C11 route it originated. On vR2, the `match` above returns nothing.

```
# vR8
delete interfaces ge-0/0/5 disable
commit
```

When the link comes back, vR8 advertises its routes again and, with the higher preference, takes the DF role back from vR1.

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
set interfaces ae0 esi df-election-type preference value 100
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
set interfaces ae0 esi df-election-type preference value 200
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
set interfaces ae0 esi df-election-type preference value 100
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
set interfaces ae0 esi df-election-type preference value 200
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
