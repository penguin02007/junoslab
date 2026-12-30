# EVPN VLAN-Based Service

# Diagram

![EVPN VLAN-based service lab topology](65-evpn-vlan-based.png)

| PE  | PE interface | CE     | Customer / site | CE interface | CE VLAN |
|-----|--------------|--------|-----------------|--------------|---------|
| vR1 | ge-0/0/5     | vCE8-1 | C8 S1           | ge-0/0/5     | 800     |
| vR8 | ge-0/0/5     | vCE8-1 | C8 S1           | ge-0/0/6     | 800     |
| vR2 | ge-0/0/5     | vCE8-2 | C8 S2           | ge-0/0/5     | 801     |
| vR7 | ge-0/0/5     | vCE8-2 | C8 S2           | ge-0/0/6     | 801     |
| vR1 | ge-0/0/6     | vCE9-1 | C9 S1           | ge-0/0/5     | 900     |
| vR7 | ge-0/0/6     | vCE9-2 | C9 S2           | ge-0/0/5     | 900     |

| Device | Interface   | Address          |
|--------|-------------|------------------|
| vCE8-1 | ae0.800     | 192.168.100.1/24 |
| vCE8-2 | ae0.801     | 192.168.100.2/24 |
| vCE9-1 | ge-0/0/5.900 | 192.168.100.1/24 |
| vCE9-2 | ge-0/0/5.900 | 192.168.100.2/24 |

The lab runs IS-IS, LDP and iBGP (AS 65000) in the core, with vRR reflecting routes to the PEs. The CEs are preconfigured. vCE8-1 and vCE8-2 each bundle both uplinks into `ae0` with LACP. vCE9-1 and vCE9-2 each have one uplink. Every CE has one tagged unit.

C8 and C9 use the same addresses. Each customer must only reach its own other site.

# Tasks

1. Verify the MPLS underlay. vR1, vR2, vR7 and vR8 must each have an LDP label-switched path to the loopbacks of the other three PEs.

2. Enable the iBGP sessions between the PEs and vRR to carry EVPN routes. The existing IPv4 unicast routes must not be affected.

3. Configure the PE side of both C8 sites. Each C8 CE must see one LACP bundle across its two PEs, and both PEs of a site must forward unicast traffic for it at the same time.

4. Configure an EVPN instance `C8-evpn` that connects C8 site 1 and site 2 in one broadcast domain, although the sites use different VLAN IDs. vCE8-1 and vCE8-2 must be able to ping each other.
   - Use route target `target:65000:800`, and route distinguisher `<loopback>:800` on each PE.

5. Configure an EVPN instance `C9-evpn` on vR1 and vR7 for C9. vCE9-1 and vCE9-2 must be able to ping each other, and must not see C8.
   - Use route target `target:65000:900`, and route distinguisher `<loopback>:900`.

6. Make vR8 the designated forwarder for C8 site 1, and vR7 for site 2, without changing the ESIs or the instance VLAN. Then look at the EVPN state:
   - Which ESI does each C8 site use, which PE was the designated forwarder before your change, and why? What does the other PE of the site do with broadcast traffic?
   - On vR1, where are the MAC addresses of vCE8-2 and vCE9-2 learned from? Why is one learned from an ESI and the other from a PE?
   - Which EVPN route types does vR1 receive for each instance, and what is each one for? Which route type does C9 not use, and why?
   - What would it take to add a third VLAN for C8 in this service model?

7. Test a link failure. On vR8, disable ge-0/0/5 towards vCE8-1 and commit.
   - Does vCE8-1 still reach vCE8-2? Which PE is now the designated forwarder for C8 site 1?
   - Which routes does vR8 withdraw, and how do the remote PEs react?
   - Re-enable the link and check that the site returns to its previous state.

8. Protect both instances against MAC address flapping. On every PE, a MAC address that moves between sites 3 times within 60 seconds must be suppressed, and released automatically after 5 minutes.

> [!Verification]
```
show bgp neighbor 172.16.0.10 | match NLRI
show lacp interfaces ae0
show evpn instance extensive
show evpn database
show route table C8-evpn.evpn.0
show route table C9-evpn.evpn.0
show route table bgp.evpn.0
show evpn database state duplicate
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

> **Task 4 - C8**
> - A VLAN-based instance has one VLAN ID. A unit with a different VLAN ID is translated to it, which is how VLAN 800 and VLAN 801 end up in one domain.
> - An EVPN instance needs `protocols evpn`, even with nothing to list under it.

> **Task 5 - C9**
> - The C9 attachment circuits are plain tagged interfaces, not bundles. netlab created `unit 0` without a VLAN ID on ge-0/0/6.
> - Each instance must only import its own customer's routes. Check `show evpn database` for both instances.
> - An EVPN instance needs `protocols evpn`, even with nothing to list under it.

> **Task 6 - EVPN state**
> - `show evpn instance extensive` lists every ESI with its designated forwarder.
> - The default election only depends on the instance VLAN and the PE addresses, so it can't be steered. Another election type lets each PE of a segment state a preference: check which value wins.
> - Both PEs of a segment must use the same election type.
> - A MAC learned on a multihomed site is advertised by both PEs of the site. Remote PEs can use both.

> **Task 7 - failure**
> - Watch `show route table bgp.evpn.0` on vR2 before and after the change. Type 1 routes come in two kinds, per ESI and per EVI.

> **Task 8 - MAC flapping**
> - EVPN tracks moves with the MAC mobility sequence number in Type 2 routes. The suppression settings belong to each instance's `protocols evpn`.
> - Check the units of each timer: they aren't all in seconds.

# Grading

`grade.py` checks Tasks 1 to 6 and Task 8 with show and ping commands only. Run it on the netlab host with the lab's multilab ID:

```
python3 grade.py --id <lab id>             # all tasks
python3 grade.py --id <lab id> --task 3 5  # selected tasks
python3 grade.py --id <lab id> -v          # include device output for failed checks
```

Task 7 and the explanations asked for in Tasks 6 and 8 are not graded. Task 8 is graded on its configuration and on no MAC being suppressed. Run the grader with the link enabled.
