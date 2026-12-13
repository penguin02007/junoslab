# EVPN with All-Active Multihoming, Type 5 Routes and CGNAT - Answer Key

| PE  | Loopback   | Site | ESI                           | LACP system ID    | CE unit  | EVPN RD          | VRF RD           |
|-----|------------|------|-------------------------------|-------------------|----------|------------------|------------------|
| vR1 | 172.16.0.1 | S1   | 00:00:00:00:00:00:00:00:07:01 | 00:00:00:00:07:01 | ae0.900  | 172.16.0.1:700   | 172.16.0.1:701   |
| vR8 | 172.16.0.8 | S1   | 00:00:00:00:00:00:00:00:07:01 | 00:00:00:00:07:01 | ae0.900  | 172.16.0.8:700   | 172.16.0.8:701   |
| vR2 | 172.16.0.2 | S2   | 00:00:00:00:00:00:00:00:07:02 | 00:00:00:00:07:02 | ae0.901  | 172.16.0.2:700   | 172.16.0.2:701   |
| vR7 | 172.16.0.7 | S2   | 00:00:00:00:00:00:00:00:07:02 | 00:00:00:00:07:02 | ae0.901  | 172.16.0.7:700   | 172.16.0.7:701   |

`C7-evpn` uses `target:65000:700` and `C7-l3` uses `target:65000:701`. The gateway is `irb.700`, 10.7.0.254/24 with MAC `00:00:5e:00:07:00` on every PE.

> [!NOTE]
> Validated on 2026-12-13 with netlab 26.09, vJunos-router 23.4R2-S2.1 and vSRX 25.2: every configuration in this key was committed on a live lab and the outputs below were observed. Labels, MACs and timers will differ in your lab.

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

## Task 3: All-active multihoming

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
set interfaces ae0 esi 00:00:00:00:00:00:00:00:07:01
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:07:01
set interfaces ae0 unit 900 encapsulation vlan-bridge
set interfaces ae0 unit 900 vlan-id 900
```

```
# vR2, vR7 - site 2
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 esi 00:00:00:00:00:00:00:00:07:02
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:07:02
set interfaces ae0 unit 901 encapsulation vlan-bridge
set interfaces ae0 unit 901 vlan-id 901
```

```
show lacp interfaces ae0
show interfaces ae0 terse
```

* On each PE, `ae0` is up with ge-0/0/5 `Collecting distributing`.
* On each CE, `show lacp interfaces ae0` shows both ge-0/0/5 and ge-0/0/6 `Collecting distributing`, with the same partner system ID.

## Task 4: EVPN instance `C7-evpn`

* `instance-type evpn` is a MAC-VRF with one broadcast domain. Its `vlan-id 900` is the VLAN of the domain. A unit with a different tag is translated, so site 2's VLAN 901 frames join the same domain as site 1's VLAN 900.
* `protocols evpn interface` lists the ESI interfaces that EVPN advertises.
* `routing-interface irb.700` gives the domain a Layer 3 gateway. All four PEs use the same address and the same MAC, so the CE's ARP entry for 10.7.0.254 stays valid whichever PE receives the traffic.

```
# vR1 - 172.16.0.1
set interfaces irb unit 700 family inet address 10.7.0.254/24
set interfaces irb unit 700 mac 00:00:5e:00:07:00
set routing-instances C7-evpn instance-type evpn
set routing-instances C7-evpn vlan-id 900
set routing-instances C7-evpn interface ae0.900
set routing-instances C7-evpn routing-interface irb.700
set routing-instances C7-evpn route-distinguisher 172.16.0.1:700
set routing-instances C7-evpn vrf-target target:65000:700
set routing-instances C7-evpn protocols evpn interface ae0.900
```

```
# vR8 - 172.16.0.8
set interfaces irb unit 700 family inet address 10.7.0.254/24
set interfaces irb unit 700 mac 00:00:5e:00:07:00
set routing-instances C7-evpn instance-type evpn
set routing-instances C7-evpn vlan-id 900
set routing-instances C7-evpn interface ae0.900
set routing-instances C7-evpn routing-interface irb.700
set routing-instances C7-evpn route-distinguisher 172.16.0.8:700
set routing-instances C7-evpn vrf-target target:65000:700
set routing-instances C7-evpn protocols evpn interface ae0.900
```

```
# vR2 - 172.16.0.2
set interfaces irb unit 700 family inet address 10.7.0.254/24
set interfaces irb unit 700 mac 00:00:5e:00:07:00
set routing-instances C7-evpn instance-type evpn
set routing-instances C7-evpn vlan-id 900
set routing-instances C7-evpn interface ae0.901
set routing-instances C7-evpn routing-interface irb.700
set routing-instances C7-evpn route-distinguisher 172.16.0.2:700
set routing-instances C7-evpn vrf-target target:65000:700
set routing-instances C7-evpn protocols evpn interface ae0.901
```

```
# vR7 - 172.16.0.7
set interfaces irb unit 700 family inet address 10.7.0.254/24
set interfaces irb unit 700 mac 00:00:5e:00:07:00
set routing-instances C7-evpn instance-type evpn
set routing-instances C7-evpn vlan-id 900
set routing-instances C7-evpn interface ae0.901
set routing-instances C7-evpn routing-interface irb.700
set routing-instances C7-evpn route-distinguisher 172.16.0.7:700
set routing-instances C7-evpn vrf-target target:65000:700
set routing-instances C7-evpn protocols evpn interface ae0.901
```

```
# vCE7-1
ping 10.7.0.2 count 3
ping 10.7.0.254 count 3
```

Both pings succeed, and repeat them from vCE7-2.

## Task 5: EVPN state

```
# vR1
show evpn instance C7-evpn extensive
show evpn database instance C7-evpn
show route table C7-evpn.evpn.0
show route table bgp.evpn.0
```

**ESI and designated forwarder:** `show evpn instance extensive` lists both ESIs. For each local ESI it shows the mode `all-active` and the designated forwarder (DF). With the default election, the PEs of a segment are ordered by address, and the VLAN number modulo the number of PEs picks the DF (900 mod 2 = 0, the first PE): vR1 for site 1 with vR8 as backup forwarder, and vR2 for site 2 with vR7 as backup.

The non-DF still forwards known unicast in both directions. It drops BUM frames arriving from the core towards the CE, so the CE gets each flooded frame once.

**MAC learning on vR1:** `show evpn database` shows vCE7-1's MAC with the active source `00:00:00:00:00:00:00:00:07:01`, and vCE7-2's MAC with `...07:02`. A MAC on a multihomed site is advertised against the segment, not against one PE. Both PEs of the segment advertise it, so a remote PE can send to either PE (aliasing), and if one PE fails, the segment's routes are withdrawn at once (mass withdrawal). You also see the gateway MAC `00:00:5e:00:07:00` with 10.7.0.254 from `irb.700`.

**Virtual gateway ESI:** `show evpn instance extensive` also lists an ESI you didn't configure, `05:00:00:fd:e8:00:00:03:84:00` on `irb.700`. Because every PE has the same gateway address and MAC, Junos treats the gateway as one multihomed segment and builds a type 5 ESI from the AS (`fd:e8` = 65000) and the VLAN (`03:84` = 900).

**Route types** in `bgp.evpn.0` (the first number of each prefix):

| Type | Name                     | Used for |
|------|--------------------------|----------|
| 1    | Ethernet auto-discovery  | Per segment: mass withdrawal and the all-active mode. Per EVI: aliasing |
| 2    | MAC/IP advertisement     | MAC addresses, with the IP when the PE knows it from ARP |
| 3    | Inclusive multicast      | Where to flood BUM traffic for the instance |
| 4    | Ethernet segment         | DF election. Only the PEs on the same segment import it |
| 5    | IP prefix                | From Task 6 on: the VRF's IP prefixes |

## Task 6: Type 5 VRF `C7-l3`

* The VRF takes over `irb.700` for routing, and `protocols evpn ip-prefix-routes` advertises its prefixes as EVPN Type 5 routes, not VPN-IPv4 routes.
* `vrf-table-label` gives the VRF one label, which the Type 5 routes carry.
* `advertise direct-nexthop` puts the next hop and label in the Type 5 route itself, with no Type 2 route needed to resolve it.
* The export policy decides which VRF routes become Type 5 routes:
  * `direct`: the C7 subnet, and on vR7 the link to CGNAT.
  * `hosts`: the `/32` of the CE on the PE's own site. The PE learns it from ARP, and installs it as `EVPN` with preference 7. Remote PEs need it for Task 7 (see below). Matching preference 7 keeps out the Type 5 routes learned from other PEs, which are also `EVPN` but preference 170, so no PE re-advertises another PE's routes.
  * `bgp`: the default route that vR7 learns from CGNAT in Task 7.

  Without any export policy, Junos still exports the subnet and the BGP default route, but **not** the host `/32`s, so vCE7-1 can't reach the Internet in Task 7.

```
# vR1 - 172.16.0.1
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term bgp from protocol bgp
set policy-options policy-statement C7-t5-export term bgp then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.1:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
```

```
# vR8 - 172.16.0.8
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term bgp from protocol bgp
set policy-options policy-statement C7-t5-export term bgp then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.8:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
```

```
# vR2 - 172.16.0.2
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term bgp from protocol bgp
set policy-options policy-statement C7-t5-export term bgp then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.2:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
```

```
# vR7 - 172.16.0.7
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term bgp from protocol bgp
set policy-options policy-statement C7-t5-export term bgp then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.7:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
```

```
show route table C7-l3.inet.0
show route table C7-l3.evpn.0
```

* `10.7.0.0/24` is `Direct` on every PE, and also arrives as Type 5 routes from the other three PEs.
* Each PE has its own site's CE as `EVPN/7` via `irb.700`, for example `10.7.0.1/32` on vR1 and vR8, and the other site's CE as `EVPN/170` Type 5 routes from both PEs of that site.
* On vRR, `bgp.evpn.0` has Type 5 routes such as `5:172.16.0.1:701::0::10.7.0.0::24/248` and `5:172.16.0.1:701::0::10.7.0.1::32/248`.

## Task 7: Internet through CGNAT

**vR7:** ge-0/0/6 goes into `C7-l3`, and the EBGP session runs inside the VRF. The export policy sends only the C7 subnet to CGNAT.

```
# vR7
set interfaces ge-0/0/6 unit 0 family inet address 172.20.20.0/31
set routing-instances C7-l3 interface ge-0/0/6.0
set policy-options policy-statement C7-to-cgnat term c7 from route-filter 10.7.0.0/24 orlonger
set policy-options policy-statement C7-to-cgnat term c7 then accept
set policy-options policy-statement C7-to-cgnat term other then reject
set routing-instances C7-l3 protocols bgp group cgnat type external
set routing-instances C7-l3 protocols bgp group cgnat peer-as 64507
set routing-instances C7-l3 protocols bgp group cgnat export C7-to-cgnat
set routing-instances C7-l3 protocols bgp group cgnat neighbor 172.20.20.1
```

**CGNAT:**

* The default route to 192.0.2.1 is static, and the export policy advertises only that route to vR7.
* Each interface needs a zone. `trust` faces vR7 and must accept BGP and ping, and `untrust` faces the Internet.
* A security policy permits traffic from trust to untrust. Return traffic is part of the same session, so no policy is needed the other way.
* The source NAT pool is a single address. Port translation is on by default, so all C7 hosts share 203.0.113.100.

The vrnetlab image may already put interfaces in zones. Check `show security zones` first, because an interface can belong to only one zone.

```
# CGNAT
set routing-options autonomous-system 64507
set routing-options static route 0.0.0.0/0 next-hop 192.0.2.1
set policy-options policy-statement default-only term default from protocol static
set policy-options policy-statement default-only term default from route-filter 0.0.0.0/0 exact
set policy-options policy-statement default-only term default then accept
set policy-options policy-statement default-only term other then reject
set protocols bgp group c7 type external
set protocols bgp group c7 peer-as 65000
set protocols bgp group c7 export default-only
set protocols bgp group c7 neighbor 172.20.20.0
set security zones security-zone trust interfaces ge-0/0/0.0 host-inbound-traffic system-services ping
set security zones security-zone trust interfaces ge-0/0/0.0 host-inbound-traffic protocols bgp
set security zones security-zone untrust interfaces ge-0/0/1.0 host-inbound-traffic system-services ping
set security policies from-zone trust to-zone untrust policy c7-out match source-address any
set security policies from-zone trust to-zone untrust policy c7-out match destination-address any
set security policies from-zone trust to-zone untrust policy c7-out match application any
set security policies from-zone trust to-zone untrust policy c7-out then permit
set security nat source pool c7-pool address 203.0.113.100/32
set security nat source rule-set c7 from zone trust
set security nat source rule-set c7 to zone untrust
set security nat source rule-set c7 rule c7-all match source-address 10.7.0.0/24
set security nat source rule-set c7 rule c7-all then source-nat pool c7-pool
```

### Verification

```
# vR7
show bgp summary instance C7-l3
show route table C7-l3.inet.0 0.0.0.0/0 exact
```

```
# vR1
show route table C7-l3.inet.0 0.0.0.0/0 exact
```

Use `exact`: without it, `show route 0.0.0.0/0` lists every route in the table.

```
# vCE7-1 and vCE7-2
ping 192.0.2.1 count 5
```

```
# CGNAT
show route receive-protocol bgp 172.20.20.0
show route advertising-protocol bgp 172.20.20.0
show security nat source summary
show security flow session destination-prefix 192.0.2.1
```

* The EBGP session is `Established`. CGNAT advertises only `0.0.0.0/0`, and receives `10.7.0.0/24`, `10.7.0.1/32` and `10.7.0.2/32` from vR7.

**Why CGNAT needs the `/32`s:** replies to vCE7-1 go from CGNAT to vR7. If vR7 only had the `10.7.0.0/24` subnet, it would ARP for 10.7.0.1 on `irb.700`. vCE7-1 answers to the gateway MAC, which every PE owns, so its LAG delivers the reply to vR1 or vR8 and vR7 never learns the address. With the Type 5 `/32` from vR1 and vR8, vR7 routes the reply across the core to the PE that owns vCE7-1.
* vR7 has the default route as `BGP`, and vR1 has it as an `EVPN` route from vR7.
* During a ping from a CE, each flow session shows the CE address on the `In` side, and the `Out` side going to `203.0.113.100` with a translated port.

### Common mistakes

| Symptom | Cause |
|---------|-------|
| NLRI shows only `inet-unicast`; `bgp.evpn.0` empty | `family evpn signaling` set at group level, or not on vRR |
| Commit error on ge-0/0/5, `Setting mtu on ae child device is not allowed` | `unit 0` or `mtu` from netlab still on a LAG member |
| CE bundles only one uplink | `lacp system-id` differs between the two PEs of the site |
| Only one PE of a site forwards unicast | `esi all-active` missing |
| CE receives flooded frames twice, or MACs move | Different ESI values on the two PEs of a site, so EVPN sees two single-homed segments |
| Ping between CEs fails, but each pings the gateway | Units use different VLAN IDs and the instance VLAN doesn't match one site, or the ESI interface is missing from the instance |
| Default route only on vR7 | The Type 5 export policy doesn't include BGP routes |
| vCE7-2 reaches 192.0.2.1 but vCE7-1 doesn't; CGNAT flow sessions show replies | Host `/32`s not exported as Type 5, so vR7 can't resolve 10.7.0.1 behind the shared gateway MAC |
| EBGP to CGNAT stays `Active` | BGP not allowed in `host-inbound-traffic` of the trust zone, or ge-0/0/0.0 in no zone |
| Pings to 192.0.2.1 fail, no flow session | No trust-to-untrust policy, or ge-0/0/1.0 in no zone |
| Flow session exists but no reply | NAT pool outside 203.0.113.0/24, the only range inet routes back to CGNAT |

## Final configuration

```
# vR1
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 esi 00:00:00:00:00:00:00:00:07:01
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:07:01
set interfaces ae0 unit 900 encapsulation vlan-bridge
set interfaces ae0 unit 900 vlan-id 900
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set interfaces irb unit 700 family inet address 10.7.0.254/24
set interfaces irb unit 700 mac 00:00:5e:00:07:00
set routing-instances C7-evpn instance-type evpn
set routing-instances C7-evpn vlan-id 900
set routing-instances C7-evpn interface ae0.900
set routing-instances C7-evpn routing-interface irb.700
set routing-instances C7-evpn route-distinguisher 172.16.0.1:700
set routing-instances C7-evpn vrf-target target:65000:700
set routing-instances C7-evpn protocols evpn interface ae0.900
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term bgp from protocol bgp
set policy-options policy-statement C7-t5-export term bgp then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.1:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
```

```
# vR8
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 esi 00:00:00:00:00:00:00:00:07:01
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:07:01
set interfaces ae0 unit 900 encapsulation vlan-bridge
set interfaces ae0 unit 900 vlan-id 900
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set interfaces irb unit 700 family inet address 10.7.0.254/24
set interfaces irb unit 700 mac 00:00:5e:00:07:00
set routing-instances C7-evpn instance-type evpn
set routing-instances C7-evpn vlan-id 900
set routing-instances C7-evpn interface ae0.900
set routing-instances C7-evpn routing-interface irb.700
set routing-instances C7-evpn route-distinguisher 172.16.0.8:700
set routing-instances C7-evpn vrf-target target:65000:700
set routing-instances C7-evpn protocols evpn interface ae0.900
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term bgp from protocol bgp
set policy-options policy-statement C7-t5-export term bgp then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.8:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
```

```
# vR2
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 esi 00:00:00:00:00:00:00:00:07:02
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:07:02
set interfaces ae0 unit 901 encapsulation vlan-bridge
set interfaces ae0 unit 901 vlan-id 901
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set interfaces irb unit 700 family inet address 10.7.0.254/24
set interfaces irb unit 700 mac 00:00:5e:00:07:00
set routing-instances C7-evpn instance-type evpn
set routing-instances C7-evpn vlan-id 900
set routing-instances C7-evpn interface ae0.901
set routing-instances C7-evpn routing-interface irb.700
set routing-instances C7-evpn route-distinguisher 172.16.0.2:700
set routing-instances C7-evpn vrf-target target:65000:700
set routing-instances C7-evpn protocols evpn interface ae0.901
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term bgp from protocol bgp
set policy-options policy-statement C7-t5-export term bgp then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.2:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
```

```
# vR7
set chassis aggregated-devices ethernet device-count 1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 gigether-options 802.3ad ae0
set interfaces ae0 flexible-vlan-tagging
set interfaces ae0 encapsulation flexible-ethernet-services
set interfaces ae0 esi 00:00:00:00:00:00:00:00:07:02
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:07:02
set interfaces ae0 unit 901 encapsulation vlan-bridge
set interfaces ae0 unit 901 vlan-id 901
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.10 family evpn signaling
set interfaces irb unit 700 family inet address 10.7.0.254/24
set interfaces irb unit 700 mac 00:00:5e:00:07:00
set routing-instances C7-evpn instance-type evpn
set routing-instances C7-evpn vlan-id 900
set routing-instances C7-evpn interface ae0.901
set routing-instances C7-evpn routing-interface irb.700
set routing-instances C7-evpn route-distinguisher 172.16.0.7:700
set routing-instances C7-evpn vrf-target target:65000:700
set routing-instances C7-evpn protocols evpn interface ae0.901
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term bgp from protocol bgp
set policy-options policy-statement C7-t5-export term bgp then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.7:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
set interfaces ge-0/0/6 unit 0 family inet address 172.20.20.0/31
set routing-instances C7-l3 interface ge-0/0/6.0
set policy-options policy-statement C7-to-cgnat term c7 from route-filter 10.7.0.0/24 orlonger
set policy-options policy-statement C7-to-cgnat term c7 then accept
set policy-options policy-statement C7-to-cgnat term other then reject
set routing-instances C7-l3 protocols bgp group cgnat type external
set routing-instances C7-l3 protocols bgp group cgnat peer-as 64507
set routing-instances C7-l3 protocols bgp group cgnat export C7-to-cgnat
set routing-instances C7-l3 protocols bgp group cgnat neighbor 172.20.20.1
```

```
# vRR
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.1 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.2 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.7 family evpn signaling
set protocols bgp group ibgp-peers-ipv4 neighbor 172.16.0.8 family evpn signaling
```

```
# CGNAT
set routing-options autonomous-system 64507
set routing-options static route 0.0.0.0/0 next-hop 192.0.2.1
set policy-options policy-statement default-only term default from protocol static
set policy-options policy-statement default-only term default from route-filter 0.0.0.0/0 exact
set policy-options policy-statement default-only term default then accept
set policy-options policy-statement default-only term other then reject
set protocols bgp group c7 type external
set protocols bgp group c7 peer-as 65000
set protocols bgp group c7 export default-only
set protocols bgp group c7 neighbor 172.20.20.0
set security zones security-zone trust interfaces ge-0/0/0.0 host-inbound-traffic system-services ping
set security zones security-zone trust interfaces ge-0/0/0.0 host-inbound-traffic protocols bgp
set security zones security-zone untrust interfaces ge-0/0/1.0 host-inbound-traffic system-services ping
set security policies from-zone trust to-zone untrust policy c7-out match source-address any
set security policies from-zone trust to-zone untrust policy c7-out match destination-address any
set security policies from-zone trust to-zone untrust policy c7-out match application any
set security policies from-zone trust to-zone untrust policy c7-out then permit
set security nat source pool c7-pool address 203.0.113.100/32
set security nat source rule-set c7 from zone trust
set security nat source rule-set c7 to zone untrust
set security nat source rule-set c7 rule c7-all match source-address 10.7.0.0/24
set security nat source rule-set c7 rule c7-all then source-nat pool c7-pool
```
