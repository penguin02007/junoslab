# LDP-Signaled L2VPN (l2circuit)

# Diagram

```
  +---------------------------------------------------------------------------------------------------+
  |                                                                                                   |
  |  MPLS core: BGP AS 65000 over Route Reflector                                                     |
  |             IS-IS area 49.0001, level-1 only | LDP                                                |
  |  C4 L2VPN:  LDP l2circuits on VLANs 512, 513, 514 (tagged CE port ge-0/0/5)                       |
  |  lo0:       172.16.0.X                                                                            |
  |                                                                                                   |
  |                                      vRR (lo0 .10)                                                |
  |                    ge-0/0/8.206 /                     \ ge-0/0/9.207                              |
  |                                /                       \                                          |
  |   vCE4-1 ---ge-0/0/5--- vR1 (lo0 .1) ---ge-0/0/0--- vR2 (lo0 .2)                                  |
  |   C4 S1                  |  [PE]                          [P]   |                                 |
  |              ge-0/0/3.118|                                      |ge-0/0/4.127                     |
  |                          |                                      |                                 |
  |   vCE4-2 ---ge-0/0/5--- vR8 (lo0 .8) --ge-0/0/2.178-- vR7 (lo0 .7) ---ge-0/0/5--- vCE4-3          |
  |   C4 S2                     [PE]                          [PE]                        C4 S3       |
  |                                                                                                   |
  +---------------------------------------------------------------------------------------------------+
```

| PE  | PE interface | CE     | Site | CE interface |
|-----|--------------|--------|------|--------------|
| vR1 | ge-0/0/5     | vCE4-1 | S1   | ge-0/0/5     |
| vR8 | ge-0/0/5     | vCE4-2 | S2   | ge-0/0/5     |
| vR7 | ge-0/0/5     | vCE4-3 | S3   | ge-0/0/5     |

| VLAN | Connection | PEs       | CE addresses                                   |
|------|------------|-----------|------------------------------------------------|
| 512  | S1 - S2    | vR1 - vR8 | vCE4-1 10.4.12.1/24, vCE4-2 10.4.12.2/24       |
| 513  | S1 - S3    | vR1 - vR7 | vCE4-1 10.4.13.1/24, vCE4-3 10.4.13.3/24       |
| 514  | S2 - S3    | vR8 - vR7 | vCE4-2 10.4.23.2/24, vCE4-3 10.4.23.3/24       |

Brings up IS-IS, LDP and iBGP (AS 65000) in the core with vRR reflecting to the PEs. vR2 and vRR are transit only. The CEs come up with tagged units for VLANs 512-514 on ge-0/0/5 (from `ce-vlans.j2`). The PE attachment circuits have **no** configuration, and there are **no** l2circuits yet.

```
netlab up
```

# Tasks

1. Verify the MPLS underlay. vR1, vR7 and vR8 must each have an LDP label-switched path to the loopbacks of the other two PEs.

2. Configure the attachment circuits on vR1, vR7 and vR8. Each CE-facing port is tagged, and each VLAN on it is a separate Layer 2 cross-connect. Configure the port so that other units on it could later use a different encapsulation.

3. Configure LDP-signaled l2circuits so that the three C4 sites are fully meshed, as shown in the VLAN table. Use the VLAN ID as the virtual circuit ID. Each CE must be able to ping the far end of every VLAN it has.

4. On vR1, find the incoming and outgoing labels of the circuit for VLAN 512, and match them against vR8's view of the same circuit. Which MTU and control-word setting were negotiated?

5. On vR8, set the MTU of ge-0/0/5 to 2000. Find out what happens to the circuits for VLAN 512 and 514 and why. Restore both circuits **without** changing the interface MTU back.

> [!IMPORTANT]
> Unlike BGP L2VPN or VPLS, an LDP l2circuit is not configured in a routing instance. Each circuit is defined under `protocols l2circuit`, per neighbor and per interface.

> [!Verification]
```
show ldp neighbor
show ldp session
show route table inet.3
show l2circuit connections
show l2circuit connections extensive
show ldp database session <PE loopback> l2circuit extensive
```

> [!Tips]
> **Task 1 - underlay**
> - Each PE's `inet.3` should have a `/32` route to the other two PE loopbacks. vR7 is two hops from vR1, through vR2 or vR8.
> - `ping mpls ldp <loopback>` tests the label-switched path itself, not just IP reachability.

> **Task 2 - attachment circuits**
> - Look at ge-0/0/5 before you change it, and start from a clean port.
> - The port needs VLAN tagging, and each unit needs an encapsulation that turns it into a VLAN circuit cross-connect. Look for a port-level encapsulation that allows a different encapsulation on each unit.
> - The CE side is already tagged. Check which VLAN IDs it uses (`show interfaces ge-0/0/5 terse` on the CE).

> **Task 3 - l2circuits**
> - The circuit labels are exchanged over **targeted** LDP sessions between PE loopbacks. Think about what LDP needs before it will form a session to a loopback that isn't directly connected.
> - There is no autodiscovery: each PE lists the remote PE loopback and the local interface for every circuit. Each PE has two circuits.
> - The virtual circuit ID must be the same on both ends of a circuit.
> - The legend at the top of `show l2circuit connections` explains every status code.

> **Task 4 - labels**
> - The label a PE advertises (output database) is the label the other PE uses as its outgoing label. Compare both ends.
> - The `extensive` output shows the MTU and VLAN ID each PE signals in its label mapping.

> **Task 5 - MTU**
> - The MTU is carried in the label mapping, and both ends must agree on it. Look at the connection status code.
> - There are two ways to fix it under `protocols l2circuit` without touching the interface: change the MTU the PE advertises, or tell the PE to accept a mismatch. Either change has to be made on both ends of each affected circuit.
