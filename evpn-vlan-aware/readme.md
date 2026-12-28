# EVPN VLAN-Aware Bundle Service

# Diagram

![EVPN VLAN-aware bundle lab topology](evpn-vlan-aware.png)

| PE  | PE interface | CE       | Site                       | CE interface | CE traffic           |
|-----|--------------|----------|----------------------------|--------------|----------------------|
| vR1 | ge-0/0/5     | vCE10-1  | C10 S1                     | ge-0/0/5     | VLAN 1001 untagged, VLAN 1002 tagged |
| vR8 | ge-0/0/5     | vCE10-1  | C10 S1                     | ge-0/0/6     | VLAN 1001 untagged, VLAN 1002 tagged |
| vR2 | ge-0/0/5     | vCE10-2a | C10 S2 (untagged, VLAN 1001) | ge-0/0/5   | untagged             |
| vR7 | ge-0/0/5     | vCE10-2a | C10 S2 (untagged, VLAN 1001) | ge-0/0/6   | untagged             |
| vR2 | ge-0/0/6     | vCE10-2b | C10 S2 (untagged, VLAN 1002) | ge-0/0/5   | untagged             |
| vR7 | ge-0/0/6     | vCE10-2b | C10 S2 (untagged, VLAN 1002) | ge-0/0/6   | untagged             |
| vR1 | ge-0/0/6     | vCE12-1  | C12 S1 (Task 8)            | ge-0/0/5     | untagged             |
| vR2 | ge-0/0/7     | vCE12-2  | C12 S2 (Task 8)            | ge-0/0/5     | untagged             |

| Device   | Interface   | Address       |
|----------|-------------|---------------|
| vCE10-1  | ae0.0       | 10.10.1.1/24 (VLAN 1001, untagged) |
| vCE10-1  | ae0.1002    | 10.10.2.1/24 (VLAN 1002, tagged)   |
| vCE10-1  | lo0.0       | 10.10.255.1/32 |
| vCE10-2a | ae0.0       | 10.10.1.2/24  |
| vCE10-2a | lo0.0       | 10.10.255.2/32 |
| vCE10-2b | ae0.0       | 10.10.2.2/24  |
| vCE12-1  | ge-0/0/5.0  | 10.12.0.1/24  |
| vCE12-2  | ge-0/0/5.0  | 10.12.0.2/24  |

The lab runs OSPF, LDP and iBGP (AS 65000) in the core, with vRR reflecting routes to the PEs.

The CEs are preconfigured, and you must not change them: the PEs have to accept the traffic as the CEs send it. Every C10 CE bundles both uplinks into `ae0` with LACP.

- vCE10-1 at site 1 sends VLAN 1001 untagged and VLAN 1002 tagged.
- Site 2 sends no tags: vCE10-2a is a host in VLAN 1001 and vCE10-2b a host in VLAN 1002.
- vCE10-1 and vCE10-2a each have a customer loopback, with a static route to the other one through VLAN 1001.

# Tasks

1. Verify the underlay. Every core router must have OSPF adjacencies in state `Full`, and vR1, vR2, vR7 and vR8 must each have an LDP label-switched path to the loopbacks of the other three PEs.

2. Enable iBGP sessions between the PEs and vRR to carry EVPN routes. The existing IPv4 unicast routes must not be affected.

3. Configure PE side of the three C10 ethernet segments: vCE10-1 on vR1 and vR8, and vCE10-2a and vCE10-2b each on vR2 and vR7, using the diagram above. Each CE must see one LACP bundle across its two PEs. Both PEs of a segment must forward unicast traffic for it at the same time.

4. Configure one EVPN instance `C10-vs` that carries VLAN 1001 and VLAN 1002 as separate broadcast domains.
   - vCE10-1 and vCE10-2a both send VLAN 1001 untagged. The PEs must place their untagged frames in VLAN 1001 before forwarding them across EVPN, and VLAN 1001 must exist as a bridge domain in `C10-vs`.
   - vCE10-1 also sends VLAN 1002 tagged on the same bundle. At site 2, vCE10-2b sends VLAN 1002 untagged.
   - Both PEs of every segment keep forwarding unicast at the same time (all-active).
   - vCE10-1 must be able to ping vCE10-2a in VLAN 1001 and vCE10-2b in VLAN 1002, and its loopback `10.10.255.1` must reach vCE10-2a's loopback `10.10.255.2`, in both directions.
   - Use route target `target:65000:1000`, and route distinguisher `<loopback>:1000` on each PE.

5. Look at how the tagged and the untagged traffic meet:
   - vCE10-1 and vCE10-2a send no VLAN tag. Which Ethernet tag do the Type 2 routes for their MACs carry, and where does each PE get it from?
   - vCE10-1's MAC appears in two Type 2 routes. Which tags do they carry, and why?
   - Does the core see a VLAN tag on VLAN 1001 frames? What does vR2 do to a VLAN 1001 frame from site 1 before it hands it to vCE10-2a?
   - On vR1, which VLAN is each site 2 host learned in? Could vCE10-2a reach vCE10-2b through C10, and why not?
   - What would site 1 need to add for a VLAN 1003? And site 2?

6. Look at the EVPN state:
   - How many Type 3 routes does each PE send, and which Ethernet tags do they carry? Compare with the VLAN-based service.
   - Which Type 1 routes does each PE send, and which Ethernet tag does the per-EVI route carry?
   - Which PE is the designated forwarder for each of the three segments? Why do vR2 and vR7 not elect the same PE for both site 2 segments?
   - How many bridge domains and MAC tables does the instance have?

7. Test a link failure. On vR7, disable ge-0/0/5 towards vCE10-2a and commit.
   - Do vCE10-2a and vCE10-2b still reach site 1? Which PE is now the designated forwarder for each site 2 segment?
   - Which routes does vR7 withdraw, and which ones does it keep? Why?
   - Re-enable the link and check that the segment returns to its previous state.

8. Optional, outside the JNCIE-SP scope. Connect vCE12-1 and vCE12-2 with EVPN over VXLAN instead of MPLS, in a VLAN-aware instance `C12-vxlan` on vR1 and vR2. Use VLAN 1200 on the PEs, VNI 11200, route target `target:65000:1200` and route distinguisher `<loopback>:1200`. The PEs' loopbacks are the VXLAN tunnel endpoints. vCE12-1 and vCE12-2 must be able to ping each other.
   - Which part of the core does VXLAN still need, and which part not?
   - Where does the VNI appear in the Type 3 route? How does vR1 learn that vR2 is a VXLAN tunnel endpoint?
   - What is the largest ping that crosses the VXLAN service, and why is it smaller than over MPLS?

> [!Verification]
```
show ospf neighbor
show bgp neighbor 172.16.0.10 | match NLRI
show lacp interfaces
show evpn instance C10-vs extensive
show evpn database instance C10-vs
show bridge mac-table instance C10-vs
show route table bgp.evpn.0
show l2-learning vxlan-tunnel-end-point remote
```

> [!Tips]
> **Task 1 - underlay**
> - Each PE's `inet.3` should have a `/32` route to every other PE loopback. OSPF provides the paths, LDP the labels.

> **Task 2 - BGP**
> - As in the other EVPN labs, netlab configures the families on each neighbor, not on the group.

> **Task 3 - multihoming**
> - vR2 and vR7 each need two LAGs, one per site 2 CE, and each LAG is its own Ethernet segment.
> - The CE only sees one bundle if both PEs of a segment send the same LACP system ID.
> - netlab created `unit 0` and an `mtu` on the CE-facing ports. A LAG member can't have either.
> - On Junos, an `ae` interface with no logical unit stays down, and LACP doesn't come up even with the ESI and system ID right. Each LAG needs its `unit 0 family bridge` from Task 4, so configure it together with the LAG.

> **Task 4 - VLAN-aware instance**
> - A VLAN-aware service on Junos is a `virtual-switch` instance with one bridge domain per VLAN, and EVPN has to be told which of its VLANs to extend.
> - A Layer 2 port can be a trunk for several VLANs, or belong to one VLAN untagged.
> - A trunk can also accept untagged frames and put them in one of its VLANs. On Junos, that is set on the physical interface, and it needs VLAN tagging enabled there.
> - `encapsulation ethernet-bridge` isn't allowed on a tagged interface.

> **Task 6 - EVPN state**
> - The second field of a Type 1, 2 or 3 route is the Ethernet tag. In a Type 1 route, the ESI comes first, shown in short form.
> - The default designated forwarder election uses a VLAN ID of the segment.

> **Task 8 - VXLAN**
> - The instance type stays the same. The bridge domain gets a VNI, and EVPN gets a different encapsulation.

# Grading

`grade.py` checks Tasks 1 to 6, and Task 8, with show and ping commands only. Run it on the netlab host with the lab's multilab ID:

```
python3 grade.py --id <lab id>                     # Tasks 1-6 and 8
python3 grade.py --id <lab id> --task 1 2 3 4 5 6  # without the optional VXLAN task
python3 grade.py --id <lab id> -v                  # include device output for failed checks
```

Task 7 and the explanations asked for in Tasks 5, 6 and 8 are not graded. Run the grader with all links enabled.
