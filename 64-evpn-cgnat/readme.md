# EVPN Type 5 Routes and Internet Access through CGNAT

# Diagram

![EVPN Type 5 routes and CGNAT lab topology](64-evpn-cgnat.png)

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
| CGNAT  | ge-0/0/0         | 172.20.20.1/31   | to vR7, zone trust                      |
| CGNAT  | ge-0/0/1         | 192.0.2.254/24   | to the Internet, zone untrust           |
| inet   | eth1             | 192.0.2.1/24     | Internet host                           |
| CGNAT  | NAT pool         | 203.0.113.12/32  | public address for C7                   |

The lab runs IS-IS, LDP and iBGP (AS 65000) in the core, with vRR reflecting routes to the PEs. The CEs are preconfigured: each bundles both uplinks into `ae0` with LACP, has one tagged unit, and uses 10.7.0.254 as its default gateway. Don't change the CEs.

The EVPN Layer 2 service for C7 is preconfigured too, so this lab starts at Layer 3:
- The iBGP sessions carry EVPN routes.
- Each site is an all-active ESI-LAG across its two PEs (ESI `::07:01` on vR1 and vR8, `::07:02` on vR2 and vR7).
- The VLAN-based instance `C7-evpn` (VLAN 900, `target:65000:700`) joins both sites in one broadcast domain.
- `irb.700` is an anycast gateway: 10.7.0.254/24 with MAC `00:00:5e:00:07:00` on all four PEs.

CGNAT is a preconfigured vSRX: it routes the Internet through 192.0.2.1 and 10.7.0.0/24 back to vR7, and translates C7 traffic to 203.0.113.12. Don't change its configuration. inet already routes 203.0.113.0/24 back to CGNAT.

# Tasks

1. Verify the starting point. Every PE has an LDP path to the other PE loopbacks and an EVPN session to vRR, and vCE7-1 and vCE7-2 can ping each other and 10.7.0.254. On vR1, which IP addresses does EVPN know for the two CEs, and where from?

2. Configure a VRF `C7-l3` on all four PEs that exchanges the C7 IP routes as EVPN Type 5 routes. Use route target `target:65000:701` and route distinguisher `<loopback>:701`.

3. Look at the VRF:
   - Which routes does each PE have in `C7-l3`, and where does each one come from?
   - Which of them does each PE advertise as Type 5 routes? Compare a Type 5 route with a Type 2 route for the same CE.

4. Configure a single static route so that C7 reaches the Internet through vR7 and CGNAT, which translates C7 traffic to 203.0.113.12/32. Use 172.20.20.0/31 on vR7's link to CGNAT. vCE7-1 and vCE7-2 must be able to ping 192.0.2.1.

5. Control the MAC table of the EVPN instance `C7-evpn` on all four PEs:
   - Limit the table to 2000 entries. Frames from new source MAC addresses must still be forwarded when it is full.
   - Allow 25 MAC addresses on the LAG to each CE, on both PEs of the site. Frames from new source MAC addresses above this limit must be dropped.
   - Remove MAC addresses after 1800 seconds without traffic. Explain why this should be longer than the ARP aging time of the gateway (20 minutes by default).
   - The pings from Tasks 1 and 4 must still work.

> [!IMPORTANT]
> Netlab must have vSRX container image (`netlab show images | grep vsrx`), see https://containerlab.dev/manual/kinds/vr-vsrx/.

> [!Verification]
```
show bgp neighbor 172.16.0.10 | match NLRI
show evpn database instance C7-evpn
show route table C7-l3.inet.0
show route table C7-l3.evpn.0
show route table bgp.evpn.0 match-prefix 5:*
show l2-learning instance detail C7-evpn
show l2-learning interface
show security nat source summary
show security flow session destination-prefix 192.0.2.1
```

> [!Tips]
> **Task 1 - starting point**
> - `show evpn database` lists the IP address next to a MAC when the PE has learned it from ARP, locally or through a Type 2 route.

> **Task 2 - Type 5**
> - An EVPN instance can't route. The VRF owns the IRB interface for routing, and advertises its prefixes as EVPN routes instead of VPN-IPv4 routes.
> - Type 5 routes need a label for the VRF.

> **Task 3 - VRF routes**
> - Look at the protocol and preference of each route. Not every route in the VRF is exported as Type 5 by default.

> **Task 4 - Internet access**
> - vR7's link to CGNAT is a VRF interface, not a core link. Think about which routing table the static route belongs in.
> - Only vR7 has the static route. The other PEs must learn the default route as a Type 5 route, so check what the VRF exports into EVPN.
> - Test from **both** CEs. The gateway MAC is the same on every PE, so think about how vR7 finds a CE that sits behind another PE when a reply comes back from CGNAT.
> - CGNAT shows what it translates with `show security flow session destination-prefix 192.0.2.1`.

> **Task 5 - MAC limits**
> - The statements are the same as in the VPLS labs 61 to 63, but this instance isn't a VPLS. Which protocol holds them?
> - The LAG is a different logical unit at each site.
> - In an all-active site, either PE can receive a frame from the CE. What would happen if only one of them had the limit?

# Grading

`grade.py` checks Tasks 1 to 5 with show and ping commands only. Run it on the netlab host with the lab's multilab ID:

```
python3 grade.py --id <lab id>             # all tasks
python3 grade.py --id <lab id> --task 2 4  # selected tasks
python3 grade.py --id <lab id> -v          # include device output for failed checks
```

The explanations asked for in Tasks 1, 3 and 5 are not graded.
