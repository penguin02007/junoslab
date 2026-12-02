# LDP-Signaled VPLS

# Diagram

```
  +---------------------------------------------------------------------------------------------------+
  |                                                                                                   |
  |  MPLS core: BGP AS 65000 over Route Reflector                                                     |
  |             IS-IS area 49.0001, level-1 only | LDP                                                |
  |  VPLS:      10.10.10.0/24, untagged CE port                                                       |
  | lo0:        172.16.0.X                                                                            |
  |                                                                                                   |
  |                                      vRR (lo0 .10)                                                |
  |                    ge-0/0/8.206 /                     \ ge-0/0/9.207                              |
  |                                /                       \                                          |
  |   vCE2-1 ---ge-0/0/5--- vR1 (lo0 .1) ---ge-0/0/0--- vR2 (lo0 .2) ---ge-0/0/5--- vCE2-2            |
  |   .21                    |  [PE]                          [PE]  |                       .22       |
  |              ge-0/0/3.118|                                      |ge-0/0/4.127                     |
  |                          |                                      |                                 |
  |   vCE3-1 ---ge-0/0/5--- vR8 (lo0 .8) --ge-0/0/2.178-- vR7 (lo0 .7) ---ge-0/0/5--- vCE2-5          |
  |   .31                       [PE]                          [PE]                          .25       |
  |                                                                                                   |
  +---------------------------------------------------------------------------------------------------+
```

| PE  | PE interface | CE     | CE interface | CE address     |
|-----|--------------|--------|--------------|----------------|
| vR1 | ge-0/0/5     | vCE2-1 | ge-0/0/5     | 10.10.10.21/24 |
| vR2 | ge-0/0/5     | vCE2-2 | ge-0/0/5     | 10.10.10.22/24 |
| vR7 | ge-0/0/5     | vCE2-5 | ge-0/0/5     | 10.10.10.25/24 |
| vR8 | ge-0/0/5     | vCE3-1 | ge-0/0/5     | 10.10.10.31/24 |

Brings up IS-IS, LDP and iBGP (AS 65000) in the core with vRR reflecting to the PEs. The CEs come up with their 10.10.10.0/24 addresses on untagged ports.

```
netlab up
```

# Tasks

1. Verify the MPLS underlay. Each PE (vR1, vR2, vR7, vR8) must have an LDP label-switched path to the loopback of every other PE.

2. Configure an LDP-signaled VPLS (RFC 4762, FEC 128) instance `blue-vpls` with `vpls-id 100` on vR1, vR2, vR7 and vR8. Connect vCE2-1, vCE2-2, vCE2-5 and vCE3-1 with **untagged** attachment circuits. Every CE must be able to ping every other CE in 10.10.10.0/24.

3. On vR8, configure a flood filter that polices broadcast, unknown-unicast and multicast (BUM) traffic received from vCE3-1 to 1 Mbps. BUM traffic from the other CEs must not be affected.

4. Configure MAC limits on vR8:
   - Limit the `blue-vpls` MAC table to 3 entries and drop frames from new source MACs once the table is full. Find out which CE loses connectivity through vR8 and explain why.
   - Limit the vCE3-1 attachment circuit to 1 MAC address.
   - Raise the table size again and confirm that all CEs can ping each other.

> [!IMPORTANT]
> vMX has no tunnel services PIC. Configure `no-tunnel-services` in the VPLS instance, or the pseudowires will not come up.

> [!Verification]
```
show ldp session
show route table inet.3
show vpls connections instance blue-vpls
show vpls mac-table instance blue-vpls
show vpls mac-table instance blue-vpls count
show vpls statistics instance blue-vpls
show firewall filter vce3-1-bum
show route forwarding-table family vpls
```

> [!Tips]
> **Task 1 - underlay**
> - Each PE's `inet.3` should have a `/32` route to every other PE's loopback. If one is missing, check the IS-IS adjacencies first, then the LDP neighbors on that path.
> - `ping mpls ldp <loopback>` tests the label-switched path itself, not just IP reachability.

> **Task 2 - VPLS**
> - An untagged attachment circuit means the **whole physical port** belongs to the VPLS. Look at which interface encapsulation fits that, and which protocol family the logical unit needs.
> - Look at the port's existing configuration before you change it. Leftover units, VLAN IDs or VLAN tagging on ge-0/0/5 will conflict with a VPLS encapsulation. Starting from a clean port is easier than removing pieces one at a time.
> - FEC 128 pseudowire labels are exchanged over **targeted** LDP sessions between PE loopbacks, not over the link sessions you verified in Task 1. Think about what LDP needs before it will form a session to a loopback that isn't directly connected.
> - LDP-signaled VPLS has no autodiscovery: each PE needs every other PE listed as a neighbor (a full mesh), and the `vpls-id` must match everywhere.
> - `show vpls connections` gives each pseudowire a status code. The legend at the top of the output tells you what a non-`Up` code means; `OL` (no outgoing label) usually points to signaling.

> **Task 3 - flood filter**
> - VPLS has its own firewall family. A filter can be applied to an attachment circuit, or to the instance's **flooded** traffic only. Think about which of those already restricts the filter to BUM traffic, so you don't have to match on the traffic type.
> - Only BUM traffic from vCE3-1 should be policed. Think about which match condition separates vCE3-1's traffic from what arrives over the pseudowires, and make sure everything else is still accepted.
> - To generate broadcasts, run `clear arp` on a CE and ping again, then watch the filter counters on vR8.

> **Task 4 - MAC limits**
> - Count how many MAC addresses vR8 has to learn for every CE to reach every other CE, then compare that with the limit.
> - The CE that loses connectivity depends on the order in which vR8 learns the MACs. `clear vpls mac-table instance blue-vpls` resets the table, so you can repeat the test and watch which MAC is left out.
> - There are two kinds of limit: one for the whole instance and one per attachment circuit. Each has its own action for what happens once it's reached.
