# LDP-Signaled VPLS with a Dual-Homed Site

# Diagram

![LDP-signaled VPLS with a dual-homed site lab topology](62-ldp-vpls-multihoming.png)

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

The lab runs IS-IS, LDP and iBGP (AS 65000) in the core, with vRR reflecting routes to the PEs. vRR is transit only. The CEs are preconfigured with tagged units for VLANs 700 and 701 (from `ce-vlans.j2`). Don't change the CEs. vCE6-2 bridges both of its uplinks in each VLAN, like a customer switch with two uplinks, and has its addresses on IRB interfaces.

# Tasks

1. Verify the MPLS underlay. vR1, vR2, vR7 and vR8 must each have an LDP label-switched path to the loopbacks of the other three PEs.

2. Configure the attachment circuits on vR1, vR2, vR7 and vR8. Each CE-facing port is tagged, and VLANs 700 and 701 must both be carried by the C6 VPLS.

3. Configure an LDP-signaled VPLS instance `C6-vpls` with `vpls-id 700` that carries both VLANs and keeps MAC learning separate per VLAN. Signal the VLAN tag in the pseudowire encapsulation. Every CE must be able to ping every other CE on both VLANs.
   - Site S2 is dual-homed. Its connection through vR7 is the primary and must always be used by the other PEs while it is available.
   - No Layer 2 loop is allowed in the C6 VPLS. You cannot use Spanning Tree Protocol.
   - After a failure, the other PEs must wait 60 seconds before they switch back to vR7.

4. Look at pseudowire state on each PE:
   - What status does vR1 show for each of its three neighbors, and what status does vR8 show for its neighbors? Explain each status.
   - Compare the LDP label databases between vR1 and vR8. Which side withholds a label, and why?
   - Why must vR7 and vR8 **not** be configured as VPLS neighbors of each other?

5. Test redundancy. Take vR7 out of C6 VPLS, confirm that vCE6-2 stays reachable through vR8, then restore vR7 and observe the switch back.

6. Control the MAC table for each C6 site in a different way. When a limit is reached, frames from new source MAC addresses must be dropped, not flooded.
   - vCE6-2: allow 100 MAC addresses in each VLAN on its attachment circuits, on both PEs it connects to. Set no limit for the whole instance on vR7 or vR8, so the other sites are not affected.
   - vCE6-3: limit the whole C6 MAC table of its PE, vR2, to 200 entries.
   - vCE6-1: set no MAC limit on vR1, but remove MAC addresses from its C6 table after 600 seconds without traffic.
   - Explain what counts towards each of the two limits, and who is affected when it is reached.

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
show l2-learning instance detail C6-vpls
show l2-learning interface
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
> - One instance can carry several VLANs and still learn MACs separately for each one.
> - Without that option, the instance commits but puts both VLAN units in one flooding domain, so a PE floods a VLAN 701 frame out of its local VLAN 700 unit, back towards the CE. With vCE6-2 bridging both uplinks, that becomes a forwarding loop through vR7 and vR8, even when the pseudowires are correct. Symptoms: pseudowires `Up` but CE pings fail, thousands of pps on the CE-facing units (`show interfaces ge-0/0/5.700 statistics detail`), and remote CE MACs learned on a PE's local interface instead of an `lsi` (`show vpls mac-table`).
> - LDP VPLS has no autodiscovery, so mesh of neighbors is built by hand. There is also no site preference as in BGP VPLS: the choice between vR7 and vR8 is made on the **remote** PEs.

> **Task 4 - pseudowire state**
> - The legend at the top of `show vpls connections` explains every status code.
> - A pseudowire needs a label in each direction. Compare the input and output label databases on both ends.
> - Remember that split horizon stops a PE from forwarding between pseudowires, but not between a pseudowire and a local interface.

> **Task 5 - redundancy**
> - Ping from vCE6-1 to vCE6-2 during the test, and keep watching vR1 for a minute after restore vR7.

> **Task 6 - MAC limits**
> - The instance's MAC table holds the MACs of every site. Which limit counts only what is learned from one attachment circuit?
> - An interface limit can be set for the whole instance or for a single interface. It can't be larger than the instance's MAC table, and that includes the default interface limit.
> - By default, frames from new source MACs are still forwarded once a limit is reached, only without being learned.

# Grading

`grade.py` checks Tasks 1 to 4 and Task 6 with show and ping commands only. Run it on the netlab host with the lab's multilab ID:

```
python3 grade.py --id <lab id>             # all tasks
python3 grade.py --id <lab id> --task 3 4  # selected tasks
python3 grade.py --id <lab id> -v          # include device output for failed checks
```

Task 5 (redundancy test) and the explanations asked for in Tasks 4 and 6 are not graded. `revert-time` is graded on its configuration. Run the grader with vR7 in service, at least a minute after any redundancy test.
