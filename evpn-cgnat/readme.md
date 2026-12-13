# EVPN with All-Active Multihoming, Type 5 Routes and CGNAT

# Diagram

![EVPN with all-active multihoming, Type 5 routes and CGNAT lab topology](evpn-cgnat.png)

| PE  | PE interface | CE     | Site | CE interface | CE VLAN |
|-----|--------------|--------|------|--------------|---------|
| vR1 | ge-0/0/5     | vCE7-1 | S1   | ge-0/0/5     | 900     |
| vR8 | ge-0/0/5     | vCE7-1 | S1   | ge-0/0/6     | 900     |
| vR2 | ge-0/0/5     | vCE7-2 | S2   | ge-0/0/5     | 901     |
| vR7 | ge-0/0/5     | vCE7-2 | S2   | ge-0/0/6     | 901     |

| Device | Interface        | Address          | Notes                                   |
|--------|------------------|------------------|-----------------------------------------|
| vCE7-1 | ae0.900          | 10.7.0.1/24      | default route to 10.7.0.254             |
| vCE7-2 | ae0.901          | 10.7.0.2/24      | default route to 10.7.0.254             |
| PEs    | gateway          | 10.7.0.254/24    | same address and MAC on all four PEs    |
| vR7    | ge-0/0/6         | 172.20.20.0/31   | to CGNAT, in the C7 VRF                 |
| CGNAT  | ge-0/0/0         | 172.20.20.1/31   | to vR7, AS 64507                        |
| CGNAT  | ge-0/0/1         | 192.0.2.254/24   | to the Internet                         |
| inet   | eth1             | 192.0.2.1/24     | Internet host                           |
| CGNAT  | NAT pool         | 203.0.113.100/32 | public address for C7                   |

The lab runs IS-IS, LDP and iBGP (AS 65000) in the core, with vRR reflecting routes to the PEs. The CEs are preconfigured: each bundles both uplinks into `ae0` with LACP, has one tagged unit, and uses 10.7.0.254 as its default gateway. CGNAT is a vSRX with only its interface addresses. inet already routes 203.0.113.0/24 back to CGNAT.

> [!IMPORTANT]
> The CGNAT node is a vSRX. netlab must have a vSRX container image (`netlab show images | grep vsrx`), see https://containerlab.dev/manual/kinds/vr-vsrx/. This lab was built with `vrnetlab/juniper_vsrx:junos-vsrx-25.2`.

# Tasks

1. Verify the MPLS underlay. vR1, vR2, vR7 and vR8 must each have an LDP label-switched path to the loopbacks of the other three PEs.

2. Enable the iBGP sessions between the PEs and vRR to carry EVPN routes. The existing IPv4 unicast routes must not be affected.

3. Configure the PE side of both multihomed sites. Each CE must see one LACP bundle across its two PEs, and both PEs of a site must forward unicast traffic for it at the same time.

4. Configure an EVPN instance `C7-evpn` that connects site 1 and site 2 in one broadcast domain, although the sites use different VLAN IDs. Give it a gateway at 10.7.0.254 that answers on every PE with the same MAC address. vCE7-1 and vCE7-2 must be able to ping each other and 10.7.0.254.
   - Use route target `target:65000:700`, and route distinguisher `<loopback>:700` on each PE.

5. Look at the EVPN state:
   - Which ESI does each site use, and which PE is the designated forwarder for it? What does the other PE of the site do with broadcast traffic?
   - On vR1, where are the MAC addresses of vCE7-1 and vCE7-2 learned from? Why does vR1 learn vCE7-1's MAC from an ESI and not from a PE?
   - Which EVPN route types does vR1 receive from vRR, and what is each one for?

6. Configure a VRF `C7-l3` on all four PEs that exchanges the C7 IP routes as EVPN Type 5 routes. Use route target `target:65000:701` and route distinguisher `<loopback>:701`. Find out which routes each PE has in the VRF.

7. vCE7-1 and vCE7-2 must be able to ping 192.0.2.1 on the Internet:
   - Run EBGP between vR7 (AS 65000) and CGNAT (AS 64507) in `C7-l3`. CGNAT advertises only a default route, and vR7 advertises the C7 routes.
   - CGNAT reaches the Internet through 192.0.2.1.
   - CGNAT translates every C7 source address to 203.0.113.100, using port translation.

> [!Verification]
```
show bgp neighbor 172.16.0.10 | match NLRI
show lacp interfaces ae0
show evpn instance C7-evpn extensive
show evpn database instance C7-evpn
show route table C7-evpn.evpn.0
show route table C7-l3.inet.0
show bgp summary instance C7-l3
show security nat source summary
show security flow session destination-prefix 192.0.2.1
```

> [!Tips]
> **Task 1 - underlay**
> - Each PE's `inet.3` should have a `/32` route to every other PE loopback. EVPN routes are resolved in `inet.3`, so this also matters to vRR.

> **Task 2 - BGP**
> - As in the BGP VPLS lab, netlab configures the families on each neighbor, not on the group.

> **Task 3 - multihoming**
> - The CE only sees one bundle if both PEs of a site send the same LACP system ID.
> - An Ethernet segment is identified by a value that both PEs of the site must configure identically, and the segment has a mode for all PEs forwarding at once.
> - netlab created `unit 0` and an `mtu` on ge-0/0/5. A LAG member can't have either.

> **Task 4 - EVPN**
> - The instance has one VLAN ID. A unit with a different VLAN ID is translated to it, which is how VLAN 900 and VLAN 901 end up in one domain.
> - An IRB interface gives the instance its gateway. For the gateway to be the same everywhere, set its MAC address by hand.
> - The ESI interfaces must also be listed under the instance's `protocols evpn`.

> **Task 5 - EVPN state**
> - `show evpn instance extensive` lists every ESI with its designated forwarder.
> - A MAC learned on a multihomed site is advertised by both PEs of the site. Remote PEs can use both.

> **Task 6 - Type 5**
> - An EVPN instance can't route. The VRF owns the IRB interface for routing, and advertises its prefixes as EVPN routes instead of VPN-IPv4 routes.
> - Type 5 routes need a label for the VRF.

> **Task 7 - CGNAT**
> - vR7's link to CGNAT is a VRF interface, not a core link.
> - On vR7, the C7 routes are direct (the IRB subnet) or learned from EVPN. On the other PEs, the default route must arrive as a Type 5 route, so check what the VRF exports into EVPN.
> - Test from **both** CEs. The gateway MAC is the same on every PE, so think about how vR7 finds a CE that sits behind another PE when a reply comes back from CGNAT.
> - A vSRX drops traffic in interfaces without a zone. The NAT rule set goes from one zone to another, and the return traffic and BGP must be allowed into the zone facing vR7.

# Grading

`grade.py` checks every task against `answer.md` with show and ping commands only. Run it on the netlab host with the lab's multilab ID:

```
python3 grade.py --id <lab id>             # all tasks
python3 grade.py --id <lab id> --task 3 7  # selected tasks
python3 grade.py --id <lab id> -v          # include device output for failed checks
```

The explanations asked for in the tasks (mostly Task 5) are not graded.
