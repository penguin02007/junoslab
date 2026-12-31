# LDP-Signaled VPLS

# Diagram

![LDP-signaled VPLS lab topology](61-ldp-vpls.png)

| PE  | PE interface | CE     | Site | CE interface | CE address     |
|-----|--------------|--------|------|--------------|----------------|
| vR1 | ge-0/0/5     | vCE2-1 | S1   | ge-0/0/5     | 10.10.10.21/24 |
| vR2 | ge-0/0/5     | vCE2-2 | S2   | ge-0/0/5     | 10.10.10.22/24 |
| vR7 | ge-0/0/5     | vCE2-5 | S3   | ge-0/0/5     | 10.10.10.25/24 |
| vR8 | ge-0/0/5     | vCE3-1 | S4   | ge-0/0/5     | 10.10.10.31/24 |

The lab runs IS-IS, LDP and iBGP (AS 65000) in the core, with vRR reflecting routes to the PEs. The CEs are preconfigured (from `topology.yml`) with their 10.10.10.0/24 addresses on untagged ports. Don't change the CEs.

# Tasks

1. Verify the MPLS underlay. Each PE (vR1, vR2, vR7, vR8) must have an LDP label-switched path to the loopback of every other PE.

2. Configure an LDP-signaled VPLS (RFC 4762, FEC 128) instance `blue-vpls` with `vpls-id 100` on vR1, vR2, vR7 and vR8. Connect vCE2-1, vCE2-2, vCE2-5 and vCE3-1 with **untagged** attachment circuits. Every CE must be able to ping every other CE in 10.10.10.0/24.

3. Configure a flood filter that polices broadcast, unknown-unicast and multicast (BUM) traffic received from vCE3-1 to 1 Mbps. BUM traffic from the other CEs must not be affected. Match vCE3-1's attachment circuit by its full logical interface name, including the unit.

4. Configure MAC limits on vR8:
   - Limit the `blue-vpls` MAC table to 16 entries and drop frames from new source MACs once the table is full. Find out whether any CE loses connectivity through vR8, and explain why.
   - Limit the vCE3-1 attachment circuit to 1 MAC address.
   - Raise the table size again, keep the drop action, and confirm that all CEs can ping each other.
   - Remove MAC addresses from vR8's table after 60 seconds without traffic. Find out what vR8 does with a frame to a MAC address that has aged out.

> [!IMPORTANT]
> vMX has no tunnel services PIC. Configure `no-tunnel-services` in the VPLS instance, or the pseudowires will not come up.

> [!Verification]
```
show ldp session
show route table inet.3
show vpls connections instance blue-vpls
show vpls mac-table instance blue-vpls
show vpls mac-table instance blue-vpls count
show l2-learning instance detail blue-vpls
show vpls statistics instance blue-vpls
show firewall filter vce3-1-bum
show route forwarding-table family vpls
```

> [!Tips]
> **Task 1 - underlay**
> - Each PE's `inet.3` should have a `/32` route to every other PE's loopback. Check IS-IS adjacencies if it is missing, then LDP neighbors.

> **Task 2 - VPLS**
> - An untagged attachment circuit means the **whole physical port** belongs to the VPLS. Look at which interface encapsulation fits that, and which protocol family the logical unit needs.
> - Leftover VLAN tagging will conflict with a VPLS encapsulation. Starting from a clean port is easier than removing pieces one at a time.
> - FEC 128 pseudowire labels are exchanged over **targeted** LDP sessions between PE loopbacks, not over the link sessions you verified in Task 1. Think about what LDP needs before it will form a session to a loopback that isn't directly connected.
> - LDP-signaled VPLS has no autodiscovery: each PE needs every other PE listed as a neighbor (a full mesh), and the `vpls-id` must match everywhere.
> - `show vpls connections` gives each pseudowire a status code. The legend at the top of the output tells you what a non-`Up` code means; `OL` (no outgoing label) usually points to signaling.

> **Task 3 - flood filter**
> - VPLS has its own firewall family. A filter can be applied to an attachment circuit, or to the instance's **flooded** traffic only. Think about which of those already restricts the filter to BUM traffic, so you don't have to match on the traffic type.
> - Only BUM traffic from vCE3-1 should be policed. Think about which match condition separates vCE3-1's traffic from what arrives over the pseudowires, and make sure everything else is still accepted.
> - Include the unit when you match on an interface: `ge-0/0/5.0`, not `ge-0/0/5`. The attachment circuit in the VPLS instance is the logical interface (unit 0), and `ge-0/0/5` is the physical port. This port has only one unit, so the short name can look as if it works. On a port with several units, each unit can be a different customer or service, and only the full name says which one you want to police.
> - `from interface` is a list. If you add `ge-0/0/5.0` with `set`, an earlier `ge-0/0/5` stays in the term until you delete it. Check with `show configuration firewall | display set`.
> - To generate broadcasts, run `clear arp` on a CE and ping again, then watch the filter counters on vR8.

> **Task 4 - MAC limits**
> - Count how many MAC addresses vR8 has to learn for every CE to reach every other CE, then compare that with the limit.
> - `clear vpls mac-table instance blue-vpls` resets the table, so you can repeat the test and watch how many MACs vR8 learns again.
> - There are two kinds of limit: one for the whole instance and one per attachment circuit. Each has its own action for what happens once it's reached.
> - The aging timer restarts with every frame from that MAC address. Stop all pings before you watch an entry disappear.

# Grading

`grade.py` checks Tasks 1 to 4 with show and ping commands only. Run it on the netlab host with the lab's multilab ID:

```
python3 grade.py --id <lab id>             # all tasks
python3 grade.py --id <lab id> --task 3 4  # selected tasks
python3 grade.py --id <lab id> -v          # include device output for failed checks
```

Task 4 is graded on its end state: the raised table size, the drop action, the limit of 1 MAC address on vCE3-1's port and the aging time. The 16-entry limit in between and the explanations are not graded. Task 3 is graded on its configuration: the grader doesn't generate BUM traffic. It looks for `ge-0/0/5.0` in the filter term, so `ge-0/0/5` without the unit fails.
