# EVPN Port-Based VLAN Bundle Service

# Diagram

![EVPN port-based VLAN bundle lab topology](evpn-vlan-bundle.png)

| PE  | PE interface | CE      | Site            | CE interface | CE traffic                          |
|-----|--------------|---------|-----------------|--------------|-------------------------------------|
| vR1 | ge-0/0/5     | vCE11-1 | C11 S1 | ge-0/0/5     | VLAN 1101, VLAN 1102, untagged      |
| vR8 | ge-0/0/5     | vCE11-1 | C11 S1 | ge-0/0/6     | VLAN 1101, VLAN 1102, untagged      |
| vR2 | ge-0/0/5     | vCE11-2 | C11 S2 | ge-0/0/5     | VLAN 1101, VLAN 1102, untagged      |
| vR7 | ge-0/0/5     | vCE11-2 | C11 S2 | ge-0/0/6     | VLAN 1101, VLAN 1102, untagged      |

| Device  | Interface | VLAN on the wire  | Address       |
|---------|-----------|-------------------|---------------|
| vCE11-1 | ae0.0     | untagged (native) | 10.11.0.1/24  |
| vCE11-1 | ae0.1101  | 1101              | 10.11.1.1/24  |
| vCE11-1 | ae0.1102  | 1102              | 10.11.2.1/24  |
| vCE11-2 | ae0.0     | untagged (native) | 10.11.0.2/24  |
| vCE11-2 | ae0.1101  | 1101              | 10.11.1.2/24  |
| vCE11-2 | ae0.1102  | 1102              | 10.11.2.2/24  |

The lab runs OSPF, LDP and iBGP (AS 65000) in the core, with vRR reflecting routes to the PEs. The CEs are preconfigured, and you must not change them: each one bundles both uplinks into `ae0` with LACP, sends VLAN 1101 and VLAN 1102 tagged, and sends its native VLAN untagged.

C11 wants one Layer 2 service that carries each site's ports as they are, whatever the frames are tagged with: the service must carry the untagged and the tagged traffic of both sites.

# Tasks

1. Verify underlay. Every core router must have OSPF adjacencies in state `Full`, and vR1, vR2, vR7 and vR8 must each have an LDP label-switched path to the loopbacks of the other three PEs.

2. Enable the iBGP sessions between the PEs and vRR to carry EVPN routes. The existing IPv4 unicast routes must not be affected.

3. Configure the PE side of both C11 sites. Each CE must see one LACP bundle across its two PEs, and both PEs of a site must forward unicast traffic for it at the same time.

4. Configure an EVPN instance `C11-evpn` that attaches each site's whole port, tagged and untagged frames alike, to one broadcast domain. Don't configure a VLAN ID on the PE, neither on the instance nor on the interface. vCE11-1 and vCE11-2 must be able to ping each other's untagged address.
   - Use route target `target:65000:1100`, and route distinguisher `<loopback>:1100` on each PE.

5. vCE11-1 must be able to ping vCE11-2 in VLAN 1101 and in VLAN 1102 without any VLAN configuration on the PEs.
   - Why tagged pings work although no PE knows VLAN 1101 or 1102?
   - Which IP addresses does vRR see in the Type 2 routes from each site, and which Ethernet tag do they carry? How many MAC entries does vR1 have for vCE11-2?
   - Why can't this service translate VLAN 1101 at site 1 into untagged frames, or another VLAN, at site 2?

6. Look at the EVPN state:
   - Which Ethernet tag do the Type 2 and Type 3 routes carry, and why?
   - How many Type 3 routes does each PE send? How many would it send with ten VLANs on the port?
   - How many bridge domains and MAC tables does the instance have? When would two hosts in different VLANs with the same MAC address break the service?
   - Which PE is the designated forwarder for each site, and why?
   - Compare this service with the VLAN-based lab and the VLAN-aware lab: what does each one need to add a VLAN?

7. Test a link failure. On vR1, disable ge-0/0/5 towards vCE11-1 and commit.
   - Does vCE11-1 still reach vCE11-2? Which PE is now the designated forwarder for site 1?
   - Re-enable the link and check that the site returns to its previous state.

> [!Verification]
```
show ospf neighbor
show bgp neighbor 172.16.0.10 | match NLRI
show lacp interfaces ae0
show evpn instance C11-evpn extensive
show evpn database instance C11-evpn
show route table bgp.evpn.0
```

> [!Tips]
> **Task 1 - underlay**
> - Each PE's `inet.3` should have a `/32` route to every other PE loopback. OSPF provides the paths, LDP the labels.

> **Task 2 - BGP**
> - As in the other EVPN labs, netlab configures the families on each neighbor, not on the group.

> **Task 3 - multihoming**
> - The CE only sees one bundle if both PEs of a site send the same LACP system ID.
> - An Ethernet segment is identified by a value that both PEs of the site must configure identically.
> - netlab created `unit 0` and an `mtu` on ge-0/0/5. A LAG member can't have either.
> - On Junos, an `ae` interface with no logical unit stays down, and LACP doesn't come up even with the ESI and system ID right. Here that unit is `ae0 unit 0 family bridge` from Task 4, so configure it together with the LAG.

> **Task 4 - port-based instance**
> - Without VLAN units, the physical interface itself needs a bridging encapsulation, and its one logical unit carries every frame.
> - An `instance-type evpn` without a `vlan-id` becomes a VLAN bundle. `show evpn instance extensive` shows the service type.
> - That includes `vlan-id none`: it makes the instance VLAN-based, normalised to untagged, and the service type line disappears.

> **Task 5 - tags**
> - The PE snoops ARP on the attachment circuit, also for frames it doesn't look into otherwise.
> - Type 2 routes disappear when the MAC ages out of the PE's table, after about five minutes without traffic. Ping first, then look.

> **Task 6 - EVPN state**
> - The second field of a Type 2 or Type 3 route is the Ethernet tag.

# Grading

`grade.py` checks Tasks 1 to 6 with show and ping commands only. Run it on the netlab host with the lab's multilab ID:

```
python3 grade.py --id <lab id>             # all tasks
python3 grade.py --id <lab id> --task 3 5  # selected tasks
python3 grade.py --id <lab id> -v          # include device output for failed checks
```

Task 7 and the explanations asked for in Tasks 5 and 6 are not graded. Run the grader with the link enabled.
