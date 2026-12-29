# EVPN-VXLAN - Answer Key

| PE  | Loopback (VTEP) | CE-facing port      | Instance    | VLAN | VNI   | RD              | RT                  |
|-----|-----------------|---------------------|-------------|------|-------|-----------------|---------------------|
| vR1 | 172.16.0.1      | ge-0/0/5, access 1200 | `C12-vxlan` | 1200 | 11200 | 172.16.0.1:1200 | target:65000:1200   |
| vR2 | 172.16.0.2      | ge-0/0/5, access 1200 | `C12-vxlan` | 1200 | 11200 | 172.16.0.2:1200 | target:65000:1200   |

The bridge-domain name (`bd1200`) is an example.

> [!NOTE]
> The EVPN-VXLAN configuration in this key was validated on 2026-12-24 with netlab 26.09 and vJunos-router 23.4R2-S2.1, as Task 8 of the evpn-vlan-aware lab, on a core that also ran MPLS. This standalone lab (OSPF-only underlay, vRR as the spine) and `grade.py` have not been run on a live lab yet. Labels, MACs and timers will differ in your lab.

## Task 1: Verify underlay

```
show ospf neighbor
show route 172.16.0.2
```

* vRR has two OSPF adjacencies in state `Full`, and vR1 and vR2 one each.
* vR1 has `172.16.0.2/32` as an `[OSPF/10]` route through vRR, and vR2 has `172.16.0.1/32`.
* `inet.3` is empty: there is no MPLS. VXLAN only needs the loopbacks to be reachable in `inet.0`.

## Task 2: BGP EVPN signaling

A family on a neighbor replaces every family from the group, and netlab puts `family inet unicast` on each neighbor, so `family evpn signaling` goes on the neighbor too.

```
# vR1, vR2
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
```

```
# vRR
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.1 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.2 family evpn signaling
```

```
show bgp neighbor 172.16.0.10 | match NLRI
```

* `NLRI for this session: inet-unicast evpn` on vR1 and vR2, and the same on vRR for both PEs.

## Task 3: VXLAN instance `C12-vxlan`

* VXLAN puts the Ethernet frame in UDP and IP between the loopbacks of the PEs. It needs IP reachability between the loopbacks, which OSPF provides, but no labels.
* The instance is a `virtual-switch`, as for a VLAN-aware service over MPLS:
  * `vtep-source-interface lo0.0` makes the loopback the tunnel endpoint.
  * The bridge domain gets `vxlan vni`.
  * `protocols evpn encapsulation vxlan`, together with `extended-vni-list`, tells EVPN to use VXLAN for that VNI.
* The CE sends untagged frames, so the PE port is an access port in VLAN 1200.

```
# vR1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 unit 0 family bridge interface-mode access
set interfaces ge-0/0/5 unit 0 family bridge vlan-id 1200
set routing-instances C12-vxlan instance-type virtual-switch
set routing-instances C12-vxlan vtep-source-interface lo0.0
set routing-instances C12-vxlan interface ge-0/0/5.0
set routing-instances C12-vxlan route-distinguisher 172.16.0.1:1200
set routing-instances C12-vxlan vrf-target target:65000:1200
set routing-instances C12-vxlan protocols evpn encapsulation vxlan
set routing-instances C12-vxlan protocols evpn extended-vni-list 11200
set routing-instances C12-vxlan bridge-domains bd1200 vlan-id 1200
set routing-instances C12-vxlan bridge-domains bd1200 vxlan vni 11200
```

```
# vR2
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 unit 0 family bridge interface-mode access
set interfaces ge-0/0/5 unit 0 family bridge vlan-id 1200
set routing-instances C12-vxlan instance-type virtual-switch
set routing-instances C12-vxlan vtep-source-interface lo0.0
set routing-instances C12-vxlan interface ge-0/0/5.0
set routing-instances C12-vxlan route-distinguisher 172.16.0.2:1200
set routing-instances C12-vxlan vrf-target target:65000:1200
set routing-instances C12-vxlan protocols evpn encapsulation vxlan
set routing-instances C12-vxlan protocols evpn extended-vni-list 11200
set routing-instances C12-vxlan bridge-domains bd1200 vlan-id 1200
set routing-instances C12-vxlan bridge-domains bd1200 vxlan vni 11200
```

### Verification - CEs

```
# vCE12-1
ping 10.12.0.2 count 3
ping 10.12.255.2 source 10.12.255.1 count 3
```

```
# vCE12-2
ping 10.12.0.1 count 3
ping 10.12.255.1 source 10.12.255.2 count 3
```

All pings must succeed.

### Common mistakes

| Symptom | Cause |
|---------|-------|
| No Type 2 or Type 3 routes from the other PE | `family evpn signaling` missing on one side of a PE-vRR session |
| `show l2-learning vxlan-tunnel-end-point remote` is empty | `vtep-source-interface` missing, or `extended-vni-list` doesn't list the VNI |
| Remote VTEP is up, but the CEs can't ping | The VNI or the VLAN differs between the PEs, or ge-0/0/5 isn't an access port in VLAN 1200 |
| Commit error on ge-0/0/5 | The old netlab unit or `mtu` is still on the port: `delete interfaces ge-0/0/5` first |

## Task 4: EVPN-VXLAN state

```
# vR1
show evpn instance C12-vxlan extensive
show l2-learning vxlan-tunnel-end-point remote
# vRR
show route table bgp.evpn.0 match-prefix 3:* extensive
```

* **What the core needs:** IP reachability between the VTEP loopbacks (OSPF here), and iBGP EVPN to exchange the MAC and VTEP information. It doesn't need MPLS, LDP or labels. vRR only reflects EVPN routes and forwards UDP/IP packets between the loopbacks: it never opens the VXLAN header, so it needs no VXLAN configuration.
* vR1 lists `172.16.0.2` as a remote VTEP for VNI 11200, and the instance shows `Encapsulation type: VXLAN`.
* **The Type 3 route:** for vR1 it is `3:172.16.0.1:1200::11200::172.16.0.1/248`, with the VNI in place of the Ethernet tag.
  * It carries the community `encapsulation:vxlan`.
  * Its PMSI attribute is of type `INGRESS-REPLICATION` with `Label 11200`: the VNI sits in the label field.
  * A PE learns its remote VTEPs from these Type 3 routes.
* **MTU:** the core links have an IP MTU of 1500. VXLAN adds 50 bytes outside the customer's frame: outer Ethernet 14, IP 20, UDP 8 and VXLAN 8.
  * The inner Ethernet header (14 bytes) is part of the 1500, so the customer's IP packet can be at most 1500 - 8 - 8 - 20 - 14 = 1450 bytes.
  * The largest ping with `do-not-fragment` is therefore `size 1422`: 1422 + 8 (ICMP) + 20 (IP) = 1450. `size 1423` fails.
  * Without VXLAN, the largest would be 1472. A real VXLAN fabric runs its core links with a larger MTU.

```
# vCE12-1
ping 10.12.0.2 size 1422 do-not-fragment count 3
ping 10.12.0.2 size 1423 do-not-fragment count 3
```

## Final configuration

```
# vR1
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 unit 0 family bridge interface-mode access
set interfaces ge-0/0/5 unit 0 family bridge vlan-id 1200
set routing-instances C12-vxlan instance-type virtual-switch
set routing-instances C12-vxlan vtep-source-interface lo0.0
set routing-instances C12-vxlan interface ge-0/0/5.0
set routing-instances C12-vxlan route-distinguisher 172.16.0.1:1200
set routing-instances C12-vxlan vrf-target target:65000:1200
set routing-instances C12-vxlan protocols evpn encapsulation vxlan
set routing-instances C12-vxlan protocols evpn extended-vni-list 11200
set routing-instances C12-vxlan bridge-domains bd1200 vlan-id 1200
set routing-instances C12-vxlan bridge-domains bd1200 vxlan vni 11200
```

```
# vR2
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 unit 0 family bridge interface-mode access
set interfaces ge-0/0/5 unit 0 family bridge vlan-id 1200
set routing-instances C12-vxlan instance-type virtual-switch
set routing-instances C12-vxlan vtep-source-interface lo0.0
set routing-instances C12-vxlan interface ge-0/0/5.0
set routing-instances C12-vxlan route-distinguisher 172.16.0.2:1200
set routing-instances C12-vxlan vrf-target target:65000:1200
set routing-instances C12-vxlan protocols evpn encapsulation vxlan
set routing-instances C12-vxlan protocols evpn extended-vni-list 11200
set routing-instances C12-vxlan bridge-domains bd1200 vlan-id 1200
set routing-instances C12-vxlan bridge-domains bd1200 vxlan vni 11200
```

```
# vRR
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.1 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.2 family evpn signaling
```
