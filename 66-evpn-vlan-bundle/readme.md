# EVPN Port-Based VLAN Bundle Service

# Diagram

![EVPN port-based VLAN bundle lab topology](66-evpn-vlan-bundle.png)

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

C11 wants one Layer 2 service that carries each site's ports - the service must carry the untagged and the tagged traffic of both sites.

# Tasks

1. Verify underlay. Every core router must have OSPF adjacencies in state `Full`, and vR1, vR2, vR7 and vR8 must each have an LDP label-switched path to the loopbacks of the other three PEs.

2. Enable the iBGP sessions between the PEs and vRR to carry EVPN routes. The existing IPv4 unicast routes must not be affected.

3. Configure the PE side of both C11 sites. Each CE must see one LACP bundle across its two PEs, and both PEs of a site must forward unicast traffic for it at the same time.

4. Configure an EVPN instance `C11-evpn` that attaches each site's port, tagged and untagged frames in one broadcast domain. Do not configure a VLAN ID on the PE, neither on the instance nor on the interface. vCE11-1 and vCE11-2 must be able to ping each other's untagged address.
   - Use route target `target:65000:1100`, and route distinguisher `<loopback>:1100` on each PE.

5. vCE11-1 must be able to ping vCE11-2 in VLAN 1101 or 1102 without any VLAN configuration on the PEs.

> [!NOTE]
> How many IP addresses does vRR see in the Type 2 routes from each site, and which Ethernet tag do they carry? How many MAC entries does vR1 have for vCE11-2?
> Why can't this service translate VLAN 1101 at site 1 into untagged frames, or another VLAN, at site 2?

6. Look at the EVPN state:
   - Which Ethernet tag do the Type 2 and Type 3 routes carry, and why?
   - How many Type 3 routes does each PE send? How many would it send with ten VLANs on the port?
   - How many bridge domains and MAC tables does the instance have? When would two hosts in different VLANs with the same MAC address break the service?
   - Which PE is the designated forwarder for each site, and why?
   - Compare this service with the VLAN-based lab and the VLAN-aware lab: what does each one need to add a VLAN?

7. Designated forwarder. Make vR8 the designated forwarder for site 1 and vR7 for site 2, with vR1 and vR2 as the backup forwarders, using preference-based DF election. Don't change the ESIs.
   - Both CEs must still reach each other's untagged address.
   - Disable vR8's link to vCE11-1. The service must stay up through vR1. Which PE is the DF now? What happens when the link comes back?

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
> - An Ethernet segment is identified by a value that both PEs of the site must configure identically. An `ae` interface with no logical unit stays down, and LACP doesn't come up if ESI and system ID is not configured properly.

> **Task 4 - port-based instance**
> - Without VLAN units, the physical interface itself needs a bridging encapsulation, and its one logical unit carries every frame.
> - An `instance-type evpn` without a `vlan-id` becomes a VLAN bundle. `show evpn instance extensive` shows the service type.

> **Task 5 - tags**
> - The PE snoops ARP on the attachment circuit, also for frames it doesn't look into otherwise.
> - Type 2 routes disappear when the MAC ages out of the PE's table, after about five minutes without traffic.

> **Task 6 - EVPN state**
> - The second field of a Type 2 or Type 3 route is the Ethernet tag.

> **Task 7 - designated forwarder**
> - The default election only depends on the PE addresses (and the VLAN, which a bundle doesn't have), so it can't be steered. Another election type lets each PE of a segment state a preference: check which value wins.
> - The election type is a property of the Ethernet segment, so it is configured with the ESI. Both PEs of a segment must use the same type.
> - `show evpn instance C11-evpn extensive` shows the algorithm, the DF and the backup forwarder for each ESI.

# Grading

`grade.py` checks Tasks 1 to 7 with show and ping commands only. Run it on the netlab host with the lab's multilab ID:

```
python3 grade.py --id <lab id>             # all tasks
python3 grade.py --id <lab id> --task 3 5  # selected tasks
python3 grade.py --id <lab id> -v          # include device output for failed checks
```

The explanations asked for in Task 6 and the link failure in Task 7 are not graded. Task 7 checks the preferences and the elected DF and backup forwarder, so run the grader with all links enabled.
