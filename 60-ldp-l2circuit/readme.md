# LDP-Signaled l2circuit

# Diagram

![LDP-signaled l2circuit lab topology](60-ldp-l2circuit.png)

| PE  | PE interface | CE     | Site | CE interface | CE loopback     |
|-----|--------------|--------|------|--------------|-----------------|
| vR1 | ge-0/0/5     | vCE4-1 | S1   | ge-0/0/5     | 10.4.255.1/32   |
| vR8 | ge-0/0/5     | vCE4-2 | S2   | ge-0/0/5     | 10.4.255.2/32   |
| vR2 | ge-0/0/5     | vCE4-3 | S3   | ge-0/0/5     | 10.4.255.3/32   |

| VLAN | Connection | PEs       | CE addresses                                   |
|------|------------|-----------|------------------------------------------------|
| 512  | S1 - S2    | vR1 - vR8 | vCE4-1 10.4.12.1/24, vCE4-2 10.4.12.2/24       |
| 513  | S1 - S3    | vR1 - vR2 | vCE4-1 10.4.13.1/24, vCE4-3 10.4.13.3/24       |
| 514  | S2 - S3    | vR8 - vR2 | vCE4-2 10.4.23.2/24, vCE4-3 10.4.23.3/24       |

The lab runs IS-IS, LDP and iBGP (AS 65000) in the core, with vRR reflecting routes to the PEs. vRR is transit only. The CEs are preconfigured (from `topology.yml` and `ce-vlans.j2`): tagged units for VLANs 512-514 on ge-0/0/5, a loopback, and a static route to each remote CE loopback through the VLAN shared with that CE. Don't change the CEs.

# Tasks

1. Verify MPLS underlay. vR1, vR2 and vR8 must each have an LDP label-switched path to the loopbacks of the other two PEs.

2. Configure attachment circuits on vR1, vR2 and vR8. Each CE-facing port is tagged, and each VLAN on it is a separate Layer 2 cross-connect. Configure the port so that other units on it could later use a different encapsulation.

3. Configure LDP-signaled l2circuits so that the three C4 sites are fully meshed, as shown in the VLAN table. Use the VLAN ID as the virtual circuit ID. Each CE must be able to ping the remote CE on each of its VLANs, and ping each remote CE loopback from its own loopback.

4. A new customer at site S1 needs jumbo frames, so vR1's CE-facing port moves to a jumbo MTU while vR8 and vR2 keep the default MTU.
   - Before you change anything, find the incoming and outgoing labels of the VLAN 512 circuit on vR1, and match them against vR8's view of the same circuit. Which MTU and control-word setting were negotiated?
   - On vR1, set the MTU of ge-0/0/5 to 9192. Find out what happens to the circuits for VLAN 512 and 513, and why.
   - Bring both circuits back up with `ignore-mtu-mismatch` under `protocols l2circuit`, **without** changing any interface MTU. vR1 must keep MTU 9192, and vR8 and vR2 keep their default MTU.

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
> - Each PE's `inet.3` should have a `/32` route to the other two PE loopbacks. vR2 and vR8 are two hops apart, through vR1.
> - `ping mpls ldp <loopback>` tests the label-switched path itself, not just IP reachability.

> **Task 2 - attachment circuits**
> - The port needs VLAN tagging, and each unit needs an encapsulation that turns it into a VLAN circuit cross-connect. Look for port-level encapsulation that allows a different encapsulation on each unit.
> - The CE side is already tagged. Check which VLAN IDs it uses (`show interfaces ge-0/0/5 terse` on the CE).

> **Task 3 - l2circuits**
> - The circuit labels are exchanged over **targeted** LDP sessions between PE loopbacks. Think about what LDP needs before it will form a session to a loopback that isn't directly connected.
> - There is no autodiscovery: each PE lists the remote PE loopback and the local interface for every circuit. Each PE has two circuits.
> - The virtual circuit ID must be the same on both ends of a circuit.
> - The legend at the top of `show l2circuit connections` explains every status code.
> - The CE static routes to the remote loopbacks only work once the matching circuit is up. Ping with `source <own loopback>`, or the reply comes back to a VLAN address.

> **Task 4 - labels and MTU**
> - The label a PE advertises (output database) is the label the other PE uses as its outgoing label. Compare both ends.
> - The `extensive` output shows the MTU and VLAN ID each PE signals in its label mapping. The signaled MTU isn't the interface MTU: work out the difference.
> - Both ends must signal the same MTU. Look at the connection status code after the change, on vR1 and on the remote PEs.
> - Each PE checks the MTU on its own. Decide where `ignore-mtu-mismatch` has to go for a circuit to come up at both ends.
