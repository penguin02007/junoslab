# EVPN Type 5 Routes and Internet Access through CGNAT - Answer Key

| PE  | Loopback   | Site | ESI                           | LACP system ID    | CE unit  | EVPN RD          | VRF RD           |
|-----|------------|------|-------------------------------|-------------------|----------|------------------|------------------|
| vR1 | 172.16.0.1 | S1   | 00:00:00:00:00:00:00:00:07:01 | 00:00:00:00:07:01 | ae0.900  | 172.16.0.1:700   | 172.16.0.1:701   |
| vR8 | 172.16.0.8 | S1   | 00:00:00:00:00:00:00:00:07:01 | 00:00:00:00:07:01 | ae0.900  | 172.16.0.8:700   | 172.16.0.8:701   |
| vR2 | 172.16.0.2 | S2   | 00:00:00:00:00:00:00:00:07:02 | 00:00:00:00:07:02 | ae0.901  | 172.16.0.2:700   | 172.16.0.2:701   |
| vR7 | 172.16.0.7 | S2   | 00:00:00:00:00:00:00:00:07:02 | 00:00:00:00:07:02 | ae0.901  | 172.16.0.7:700   | 172.16.0.7:701   |

The ESIs, LACP system IDs, `C7-evpn` (`target:65000:700`) and the gateway are preconfigured by `evpn-l2.j2`. The task configuration is `C7-l3` with `target:65000:701`. The gateway is `irb.700`, 10.7.0.254/24 with MAC `00:00:5e:00:07:00` on every PE.

> [!NOTE]
> Validated on 2026-12-19 with netlab 26.09, vJunos-router 23.4R2-S2.1 and vSRX 25.2: the lab was built with its preconfiguration, every configuration in this key was committed, and the outputs below were observed. `grade.py` was changed on 2026-12-30 (it now ignores deactivated statements) and hasn't been run on a live lab since. Labels, MACs and timers will differ in your lab.

## Preconfiguration

`evpn-l2.j2` configures the EVPN Layer 2 service that the `65-evpn-vlan-based` lab builds by hand: `family evpn signaling` on every iBGP neighbor, the all-active ESI-LAG `ae0` on each PE, the VLAN-based instance `C7-evpn` with VLAN 900 (site 2's VLAN 901 is translated), and the anycast gateway `irb.700`, 10.7.0.254/24 with MAC `00:00:5e:00:07:00` on all four PEs.

## Task 1: Verify the starting point

```
show route table inet.3 protocol ldp
show bgp neighbor 172.16.0.10 | match NLRI
show evpn database instance C7-evpn
```

```
# vCE7-1
ping 10.7.0.2 count 3
ping 10.7.0.254 count 3
```

* Each PE has `[LDP/9]` routes to the other three PE loopbacks, and `NLRI for this session` to vRR lists `inet-unicast evpn`.
* Both pings succeed from both CEs.
* On vR1, `show evpn database` lists 10.7.0.1 with vCE7-1's MAC against ESI `::07:01`, learned locally from ARP on `irb.700`. 10.7.0.2 is listed with vCE7-2's MAC against ESI `::07:02`, learned from the Type 2 MAC/IP routes of vR2 and vR7. The gateway 10.7.0.254 appears once, with MAC `00:00:5e:00:07:00` from `irb.700`: every PE advertises the same MAC and IP in the same VLAN.

## Task 2: Type 5 VRF `C7-l3`

* The VRF takes over `irb.700` for routing, and `protocols evpn ip-prefix-routes` advertises its prefixes as EVPN Type 5 routes, not VPN-IPv4 routes.
* `vrf-table-label` gives the VRF one label, which the Type 5 routes carry.
* `advertise direct-nexthop` puts the next hop and label in the Type 5 route itself, with no Type 2 route needed to resolve it.
* The export policy decides which VRF routes become Type 5 routes:
  * `direct`: the C7 subnet, and on vR7 the link to CGNAT.
  * `hosts`: the `/32` of the CE on the PE's own site. The PE learns it from ARP, and installs it as `EVPN` with preference 7. Remote PEs need it for Task 4. Matching preference 7 keeps out the Type 5 routes learned from other PEs, which are also `EVPN` but preference 170, so no PE re-advertises another PE's routes.
  * `static`: the default route that vR7 points at CGNAT in Task 4. The other PEs only learn it as a Type 5 route.

  Without any export policy, Junos exports the subnet but **not** the host `/32`s, so vCE7-1 can't reach the Internet in Task 4.

```
# vR1 - 172.16.0.1
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term static from protocol static
set policy-options policy-statement C7-t5-export term static then accept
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
set policy-options policy-statement C7-t5-export term static from protocol static
set policy-options policy-statement C7-t5-export term static then accept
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
set policy-options policy-statement C7-t5-export term static from protocol static
set policy-options policy-statement C7-t5-export term static then accept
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
set policy-options policy-statement C7-t5-export term static from protocol static
set policy-options policy-statement C7-t5-export term static then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.7:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
```

## Task 3: VRF routes

```
show route table C7-l3.inet.0
show route table C7-l3.evpn.0
```

* `10.7.0.0/24` is `Direct` on every PE, and also arrives as Type 5 routes from the other three PEs.
* Each PE has its own site's CE as `EVPN/7` via `irb.700`, for example `10.7.0.1/32` on vR1 and vR8, and the other site's CE as `EVPN/170` Type 5 routes from both PEs of that site.
* On vRR, `bgp.evpn.0` has Type 5 routes such as `5:172.16.0.1:701::0::10.7.0.0::24/248` and `5:172.16.0.1:701::0::10.7.0.1::32/248`.


**Type 5 compared with Type 2:** for vCE7-1, vR1 advertises both routes:

| | Type 2 (MAC/IP) | Type 5 (IP prefix) |
|---|---|---|
| Route | `2:172.16.0.1:700::900::<mac>::10.7.0.1/304` | `5:172.16.0.1:701::0::10.7.0.1::32/248` |
| Instance, RD, RT | `C7-evpn`, `:700`, `target:65000:700` | `C7-l3`, `:701`, `target:65000:701` |
| Carries | MAC, IP, ESI, the MAC-VRF label | Prefix and length, the VRF label, no MAC |
| Imported by | MAC-VRFs: bridging | VRFs: routing |

With `advertise direct-nexthop`, the Type 5 route carries its own next hop and label, so a remote PE can route to it without any Type 2 route.

**Default export:** with no export policy, each PE exports its direct routes (the subnet) as Type 5, but not the host `/32`s that it learned as `EVPN/7` from ARP on `irb.700`. The `hosts` term of `C7-t5-export` adds them, which Task 4 needs.

## Task 4: Internet through CGNAT

CGNAT is preconfigured (`cgnat.j2`): zones `trust` (ge-0/0/0, to vR7) and `untrust` (ge-0/0/1, to inet), a trust-to-untrust permit policy, a static default route to 192.0.2.1, a static route for 10.7.0.0/24 back to vR7, and source NAT of 10.7.0.0/24 to the pool `203.0.113.12/32`. A pool of one address uses port translation by default, so all C7 hosts share 203.0.113.12. Nothing is configured on CGNAT in this task.

**vR7:** ge-0/0/6 goes into `C7-l3`, and the single static route is the VRF's default route to CGNAT.

```
# vR7
set interfaces ge-0/0/6 unit 0 family inet address 172.20.20.0/31
set routing-instances C7-l3 interface ge-0/0/6.0
set routing-instances C7-l3 routing-options static route 0.0.0.0/0 next-hop 172.20.20.1
```

**The other PEs** need no static route. The `static` term of `C7-t5-export` (Task 2) advertises vR7's default route as a Type 5 route, so vR1, vR2 and vR8 install it as `EVPN` with vR7 as the next hop. If the Task 2 policy has no term for static routes, the default route stays on vR7 and only vCE7-2 traffic that lands on vR7 reaches the Internet.

### Verification

```
# vR7
show route table C7-l3.inet.0 0.0.0.0/0 exact
show route table C7-l3.inet.0 10.7.0.1/32 exact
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
show security nat source summary
show security flow session destination-prefix 192.0.2.1
```

* vR7 has the default route as `Static` to 172.20.20.1 on ge-0/0/6.0. vR1, vR2 and vR8 have it as `EVPN`.
* vR7 has `10.7.0.1/32` as an `EVPN` route from vR1 and vR8.
* During a ping from a CE, each flow session shows the CE address on the `In` side, and the `Out` side going to `203.0.113.12` with a translated port.

**Why vR7 needs the `/32`s:** CGNAT sends every reply for 10.7.0.0/24 to vR7. If vR7 only had the `10.7.0.0/24` subnet, it would ARP for 10.7.0.1 on `irb.700`. vCE7-1 answers to the gateway MAC, which every PE owns, so its LAG delivers the reply to vR1 or vR8 and vR7 never learns the address. With the Type 5 `/32` from vR1 and vR8, vR7 routes the reply across the core to the PE that owns vCE7-1.

### Common mistakes

| Symptom | Cause |
|---------|-------|
| No Type 5 routes on vRR | `protocols evpn ip-prefix-routes` missing in `C7-l3` |
| Default route only on vR7 | The Type 5 export policy doesn't include static routes |
| vCE7-2 reaches 192.0.2.1 but vCE7-1 doesn't; CGNAT flow sessions show replies | Host `/32`s not exported as Type 5, so vR7 can't resolve 10.7.0.1 behind the shared gateway MAC |
| vR7 can't ping 172.20.20.1 from `C7-l3` | ge-0/0/6.0 not in the VRF, or its address configured in the master instance |
| Pings to 192.0.2.1 fail, no flow session on CGNAT | The static route is in the master instance (`routing-options`), not in `C7-l3` |

## Task 5: MAC limits in EVPN

The instance is EVPN, so the statements are under `protocols evpn` instead of `protocols vpls`:

```
# vR1, vR8
set routing-instances C7-evpn protocols evpn mac-table-size 2000
set routing-instances C7-evpn protocols evpn mac-table-aging-time 1800
set routing-instances C7-evpn protocols evpn interface ae0.900 interface-mac-limit 25
set routing-instances C7-evpn protocols evpn interface ae0.900 interface-mac-limit packet-action drop
```

```
# vR2, vR7
set routing-instances C7-evpn protocols evpn mac-table-size 2000
set routing-instances C7-evpn protocols evpn mac-table-aging-time 1800
set routing-instances C7-evpn protocols evpn interface ae0.901 interface-mac-limit 25
set routing-instances C7-evpn protocols evpn interface ae0.901 interface-mac-limit packet-action drop
```

* **Table size:** 2000 is above the default interface limit of 1024, so no instance-level `interface-mac-limit` is needed. Without `packet-action drop`, a full table doesn't block anyone: new MACs are forwarded but not learned, and not advertised as Type 2 routes.
* **Interface limit:** it goes on the site's LAG unit with `packet-action drop`, so one site can't fill the EVPN tables of all PEs with Type 2 routes. Both PEs of an all-active site need the same limit. The CE's LAG hashes each flow to one of the two uplinks, so with a limit on one PE only, what happens to a new host depends on the uplink its frames take.
* **Aging time:** the gateway `irb.700` keeps an ARP entry for 20 minutes (1200 seconds). With the default MAC aging of 300 seconds, a quiet host's MAC disappears while its ARP entry still exists. The PE then routes packets to a MAC it no longer knows, and floods them. With 1800 seconds the ARP entry expires first, and the ARP refresh keeps the MAC in the table.

```
show l2-learning instance detail C7-evpn
show l2-learning interface
```

* `show l2-learning instance detail` lists a MAC limit of 2000 and `mac age: 1800000` (milliseconds).
* `show l2-learning interface` lists a MAC limit of 25 and the flag `AD` (packet action drop) for the LAG unit.

## Final configuration

Only the task configuration. The EVPN Layer 2 service is in `evpn-l2.j2`, and CGNAT in `cgnat.j2`.

```
# vR1
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term static from protocol static
set policy-options policy-statement C7-t5-export term static then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.1:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
set routing-instances C7-evpn protocols evpn mac-table-size 2000
set routing-instances C7-evpn protocols evpn mac-table-aging-time 1800
set routing-instances C7-evpn protocols evpn interface ae0.900 interface-mac-limit 25
set routing-instances C7-evpn protocols evpn interface ae0.900 interface-mac-limit packet-action drop
```

```
# vR8
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term static from protocol static
set policy-options policy-statement C7-t5-export term static then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.8:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
set routing-instances C7-evpn protocols evpn mac-table-size 2000
set routing-instances C7-evpn protocols evpn mac-table-aging-time 1800
set routing-instances C7-evpn protocols evpn interface ae0.900 interface-mac-limit 25
set routing-instances C7-evpn protocols evpn interface ae0.900 interface-mac-limit packet-action drop
```

```
# vR2
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term static from protocol static
set policy-options policy-statement C7-t5-export term static then accept
set policy-options policy-statement C7-t5-export term other then reject
set routing-instances C7-l3 instance-type vrf
set routing-instances C7-l3 interface irb.700
set routing-instances C7-l3 route-distinguisher 172.16.0.2:701
set routing-instances C7-l3 vrf-target target:65000:701
set routing-instances C7-l3 vrf-table-label
set routing-instances C7-l3 protocols evpn ip-prefix-routes advertise direct-nexthop
set routing-instances C7-l3 protocols evpn ip-prefix-routes export C7-t5-export
set routing-instances C7-evpn protocols evpn mac-table-size 2000
set routing-instances C7-evpn protocols evpn mac-table-aging-time 1800
set routing-instances C7-evpn protocols evpn interface ae0.901 interface-mac-limit 25
set routing-instances C7-evpn protocols evpn interface ae0.901 interface-mac-limit packet-action drop
```

```
# vR7
set policy-options policy-statement C7-t5-export term direct from protocol direct
set policy-options policy-statement C7-t5-export term direct then accept
set policy-options policy-statement C7-t5-export term hosts from protocol evpn
set policy-options policy-statement C7-t5-export term hosts from preference 7
set policy-options policy-statement C7-t5-export term hosts from route-filter 10.7.0.0/24 prefix-length-range /32-/32
set policy-options policy-statement C7-t5-export term hosts then accept
set policy-options policy-statement C7-t5-export term static from protocol static
set policy-options policy-statement C7-t5-export term static then accept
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
set routing-instances C7-l3 routing-options static route 0.0.0.0/0 next-hop 172.20.20.1
set routing-instances C7-evpn protocols evpn mac-table-size 2000
set routing-instances C7-evpn protocols evpn mac-table-aging-time 1800
set routing-instances C7-evpn protocols evpn interface ae0.901 interface-mac-limit 25
set routing-instances C7-evpn protocols evpn interface ae0.901 interface-mac-limit packet-action drop
```
