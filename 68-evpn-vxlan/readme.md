# EVPN-VXLAN

# Diagram

![EVPN-VXLAN lab topology](68-evpn-vxlan.png)

| PE  | PE interface | CE      | Site   | CE interface | CE address    | CE loopback    |
|-----|--------------|---------|--------|--------------|---------------|----------------|
| vR1 | ge-0/0/5     | vCE12-1 | C12 S1 | ge-0/0/5     | 10.12.0.1/24  | 10.12.255.1/32 |
| vR2 | ge-0/0/5     | vCE12-2 | C12 S2 | ge-0/0/5     | 10.12.0.2/24  | 10.12.255.2/32 |

| Router | Loopback        | Role                                   |
|--------|-----------------|----------------------------------------|
| vR1    | 172.16.0.1/32   | PE (VTEP)                              |
| vR2    | 172.16.0.2/32   | PE (VTEP)                              |
| vRR    | 172.16.0.10/32  | Spine: route reflector and IP transit  |

The underlay runs OSPF area 0 only: there is no MPLS or LDP in this lab. vR1 and vR2 peer with vRR over iBGP (AS 65000), and vRR reflects their routes. The CEs are preconfigured (from `topology.yml` and `ce.j2`): an untagged address on ge-0/0/5, a loopback, and a static route to the other CE's loopback. Don't change the CEs.

C12 wants one Layer 2 segment between its two sites, carried over VXLAN.

# Tasks

1. Verify the underlay. vR1, vR2 and vRR must have OSPF adjacencies in state `Full`, and vR1 and vR2 must each have a route to the other's loopback.

2. Enable the iBGP sessions between the PEs and vRR to carry EVPN routes. The existing IPv4 unicast routes must not be affected.

3. Configure a VLAN-aware EVPN instance `C12-vxlan` on vR1 and vR2 that carries C12 over VXLAN:
   - VLAN 1200 on the PEs, mapped to VNI 11200. The CE-facing port is an untagged member of VLAN 1200.
   - Route target `target:65000:1200`, and route distinguisher `<loopback>:1200` on each PE.
   - Each PE's loopback is its VXLAN tunnel endpoint (VTEP).
   - vCE12-1 and vCE12-2 must be able to ping each other's address, and each other's loopback from their own loopback.

4. Look at the EVPN-VXLAN state:
   - Which part of a core does VXLAN need, and which part does it not need? Why doesn't vRR need any VXLAN configuration?
   - Where does the VNI appear in the Type 3 route? How does vR1 learn that vR2 is a VTEP?
   - What is the largest ping from vCE12-1 to vCE12-2 with `do-not-fragment`, and where does the difference to 1472 go?

> [!IMPORTANT]
> VXLAN doesn't use labels from the core. The PE puts the customer's Ethernet frame in UDP and IP between the VTEP loopbacks, so all the core has to provide is IP reachability between those loopbacks.

> [!Verification]
```
show ospf neighbor
show route 172.16.0.2
show bgp neighbor 172.16.0.10 | match NLRI
show evpn instance C12-vxlan extensive
show l2-learning vxlan-tunnel-end-point remote
show evpn database instance C12-vxlan
show route table bgp.evpn.0
```

> [!Tips]
> **Task 1 - underlay**
> - The loopback routes come from OSPF in `inet.0`. Without MPLS, `inet.3` stays empty, and VXLAN doesn't need it.

> **Task 2 - BGP**
> - As in the other EVPN labs, netlab configures the families on each neighbor, not on the group. Adding a family to a session resets it.

> **Task 3 - VXLAN instance**
> - The instance is a `virtual-switch`, as for a VLAN-aware service over MPLS. The bridge domain gets a VNI, and EVPN gets a different encapsulation and has to be told which VNIs to extend.
> - The VTEP source is set in the instance.
> - The CE frames are untagged, so the PE port is an access port in VLAN 1200.
> - Ping the loopbacks with `source <own loopback>`.

> **Task 4 - state**
> - The second field of a Type 2 or Type 3 route is the Ethernet tag.
> - The core links have an IP MTU of 1500. Count the bytes the VXLAN encapsulation adds outside the customer's IP packet.

# Grading

`grade.py` checks Tasks 1 to 4 with show and ping commands only. Run it on the netlab host with the lab's multilab ID:

```
python3 grade.py --id <lab id>             # all tasks
python3 grade.py --id <lab id> --task 3 4  # selected tasks
python3 grade.py --id <lab id> -v          # include device output for failed checks
```

The explanations asked for in Task 4 are not graded. Task 4 checks the remote VTEPs, the Type 3 routes and the largest ping that crosses the service.
