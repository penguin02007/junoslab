# LDP-Signaled VPLS with a Dual-Homed Site

# Diagram

```
  +---------------------------------------------------------------------------------------------------+
  |                                                                                                   |
  |  MPLS core: BGP AS 65000 over Route Reflector                                                     |
  |             IS-IS area 49.0001, level-1 only | LDP                                                |
  |  C6 VPLS:   VLANs 700, 701 (tagged CE ports); site S2 dual-homed to vR7 and vR8                   |
  |  lo0:       172.16.0.X                                                                            |
  |                                                                                                   |
  |                                      vRR (lo0 .10)                                                |
  |                    ge-0/0/8.206 /                     \ ge-0/0/9.207                              |
  |                                /                       \                                          |
  |   vCE6-1 ---ge-0/0/5--- vR1 (lo0 .1) ---ge-0/0/0--- vR2 (lo0 .2) ---ge-0/0/5--- vCE6-3            |
  |   C6 S1                  |  [PE]                          [PE]  |                       C6 S3     |
  |              ge-0/0/3.118|                                      |ge-0/0/4.127                     |
  |                          |                                      |                                 |
  |                         vR8 (lo0 .8) --ge-0/0/2.178-- vR7 (lo0 .7)                                |
  |                          [PE]                           [PE]                                      |
  |                  ge-0/0/5 \                             / ge-0/0/5                                |
  |                            \                           /                                          |
  |                    ge-0/0/6 +-------- vCE6-2 ---------+ ge-0/0/5                                  |
  |                                       C6 S2                                                       |
  |                                                                                                   |
  +---------------------------------------------------------------------------------------------------+
```

| PE  | PE interface | CE     | Site | CE interface |
|-----|--------------|--------|------|--------------|
| vR1 | ge-0/0/5     | vCE6-1 | S1   | ge-0/0/5     |
| vR7 | ge-0/0/5     | vCE6-2 | S2   | ge-0/0/5     |
| vR8 | ge-0/0/5     | vCE6-2 | S2   | ge-0/0/6     |
| vR2 | ge-0/0/5     | vCE6-3 | S3   | ge-0/0/5     |

| VLAN | Subnet         | vCE6-1     | vCE6-2           | vCE6-3     |
|------|----------------|------------|------------------|------------|
| 700  | 10.6.70.0/24   | .1         | .2 (irb.700)     | .3         |
| 701  | 10.6.71.0/24   | .1         | .2 (irb.701)     | .3         |

Brings up IS-IS, LDP and iBGP (AS 65000) in the core with vRR reflecting to the PEs. vRR is transit only. The CEs come up with tagged units for VLANs 700 and 701 (from `ce-vlans.j2`). vCE6-2 bridges both of its uplinks in each VLAN, like a customer switch with two uplinks, and has its addresses on IRB interfaces.

```
netlab up
```

# Tasks

1. Verify the MPLS underlay. vR1, vR2, vR7 and vR8 must each have an LDP label-switched path to the loopbacks of the other three PEs.

2. Configure the attachment circuits on vR1, vR2, vR7 and vR8. Each CE-facing port is tagged, and VLANs 700 and 701 must both be carried by the C6 VPLS. Configure the port so that other units on it could later use a different encapsulation.

3. Configure an LDP-signaled VPLS instance `C6-vpls` with `vpls-id 700` that carries both VLANs and keeps MAC learning separate per VLAN. Signal the VLAN tag in the pseudowire encapsulation. Every CE must be able to ping every other CE on both VLANs.
   - Site S2 is dual-homed. Its connection through vR7 is the primary and must always be used by the other PEs while it is available.
   - No Layer 2 loop is allowed in the C6 VPLS. You cannot use Spanning Tree Protocol.
   - After a failure, the other PEs must wait 60 seconds before they switch back to vR7.

4. Look at the pseudowire state on each PE:
   - What status does vR1 show for each of its three neighbors, and what status does vR8 show for its neighbors? Explain each status.
   - Compare the LDP label databases between vR1 and vR8. Which side withholds a label, and why?
   - Why must vR7 and vR8 **not** be configured as VPLS neighbors of each other?

5. Test the redundancy. Take vR7 out of the C6 VPLS, confirm that vCE6-2 stays reachable through vR8, then restore vR7 and observe the switch back.

6. Limit the C6 MAC table to 100 entries on every PE. When the limit is reached, frames from new source MAC addresses must be dropped, not flooded.

> [!IMPORTANT]
> vMX has no tunnel services PIC. Configure `no-tunnel-services` in the VPLS instance, or the pseudowires will not come up.

> [!Verification]
```
show ldp neighbor
show ldp session
show route table inet.3
show vpls connections instance C6-vpls
show vpls connections instance C6-vpls extensive
show ldp database l2circuit session <PE loopback>
show vpls mac-table instance C6-vpls
show route forwarding-table family vpls
```

> [!Tips]
> **Task 1 - underlay**
> - Each PE's `inet.3` should have a `/32` route to every other PE loopback.
> - `ping mpls ldp <loopback>` tests the label-switched path itself, not just IP reachability.

> **Task 2 - attachment circuits**
> - The VPLS units need an encapsulation that makes a VLAN unit part of a VPLS. Look for port-level encapsulation that allows a different encapsulation on each unit.
> - The CE side is already tagged. Check which VLAN IDs it uses (`show interfaces terse` on the CE).

> **Task 3 - VPLS**
> - One instance can carry several VLANs and still learn MACs separately for each one. Look at the `vlan-id` options of a VPLS routing instance.
> - Without that option, the instance commits but puts both VLAN units in one flooding domain, so a PE floods a VLAN 701 frame out of its local VLAN 700 unit, back towards the CE. With vCE6-2 bridging both uplinks, that becomes a forwarding loop through vR7 and vR8, even when the pseudowires are correct. Symptoms: pseudowires `Up` but CE pings fail, thousands of pps on the CE-facing units (`show interfaces ge-0/0/5.700 statistics detail`), and remote CE MACs learned on a PE's local interface instead of an `lsi` (`show vpls mac-table`).
> - The default pseudowire encapsulation is `ethernet`. Think about which encapsulation type signals the VLAN tag, and remember it has to match on every PE.
> - LDP VPLS has no autodiscovery, so the mesh of neighbors is built by hand. There is also no site preference as in BGP VPLS: the choice between vR7 and vR8 is made on the **remote** PEs.
> - vCE6-2 forwards frames between its two uplinks. Think about what happens to a broadcast if vR7 and vR8 both forward C6 traffic at the same time.

> **Task 4 - pseudowire state**
> - The legend at the top of `show vpls connections` explains every status code.
> - A pseudowire needs a label in each direction. Compare the input and output label databases on both ends.
> - Remember that split horizon stops a PE from forwarding between pseudowires, but not between a pseudowire and a local interface.

> **Task 5 - redundancy**
> - Deactivating the routing instance on vR7 is enough to simulate its failure. `rollback 1` brings it back.
> - Ping from vCE6-1 to vCE6-2 during the test, and keep watching vR1 for a minute after you restore vR7.

> **Task 6 - MAC limits**
> - There is a limit for the whole instance and one per interface, and the per-interface limit can't be larger than the instance table.
> - By default, frames from unknown source MACs are flooded once the table is full.
