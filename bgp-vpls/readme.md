# BGP-Signaled VPLS with a Multihomed Site

# Diagram

![BGP-signaled VPLS with a multihomed site lab topology](bgp-vpls.png)

| PE  | PE interface | CE     | Site | CE interface |
|-----|--------------|--------|------|--------------|
| vR1 | ge-0/0/5     | vCE5-1 | S1   | ge-0/0/5     |
| vR7 | ge-0/0/5     | vCE5-2 | S2   | ge-0/0/5     |
| vR8 | ge-0/0/5     | vCE5-2 | S2   | ge-0/0/6     |
| vR2 | ge-0/0/5     | vCE5-3 | S3   | ge-0/0/5     |

| VLAN | Subnet         | vCE5-1     | vCE5-2           | vCE5-3     |
|------|----------------|------------|------------------|------------|
| 600  | 10.5.60.0/24   | .1         | .2 (irb.600)     | .3         |
| 601  | 10.5.61.0/24   | .1         | .2 (irb.601)     | .3         |

The lab runs IS-IS, LDP and iBGP (AS 65000) in the core, with vRR reflecting routes to the PEs. The CEs start with tagged units for VLANs 600 and 601 (from `ce-vlans.j2`). vCE5-2 bridges both of its uplinks in each VLAN, like a customer switch with two uplinks, and has its addresses on IRB interfaces.

# Tasks

1. Verify the MPLS underlay. vR1, vR2, vR7 and vR8 must each have an LDP label-switched path to the loopbacks of the other three PEs.

2. Configure the attachment circuits on vR1, vR2, vR7 and vR8. Each CE-facing port is tagged, and VLANs 600 and 601 must both be carried by the C5 VPLS.

3. Enable the iBGP sessions between the PEs and vRR to carry BGP VPLS routes. The existing IPv4 unicast routes must not be affected. vRR must not have a VPLS instance.

4. Configure a BGP-signaled VPLS instance `C5-vpls` on vR1, vR2, vR7 and vR8 that carries both VLANs and keeps MAC learning separate per VLAN. Every CE must be able to ping every other CE on both VLANs.
   - Use route target `target:65000:600`, and a unique route distinguisher on each PE, built from its loopback address and 600.
   - Site S1 is site 1, S2 is site 2 and S3 is site 3. The instance must accept no more than 8 sites.
   - Site S2 is multihomed. vR7 must forward for S2 whenever it is available, and vR8 must take over only when vR7 is not. The choice must be made by vR7 and vR8, not with configuration on vR1 and vR2.
   - No Layer 2 loop is allowed in the C5 VPLS. You cannot use Spanning Tree Protocol.

5. Look at the VPLS state:
   - What does `show vpls connections` show on vR1, vR7 and vR8? Explain each status that is not `Up`.
   - Which local preference do vR7 and vR8 advertise to vRR for site 2, and where does it come from?
   - How many routes for site 2 does vR1 receive from vRR? Why does each PE need its own route distinguisher?

6. Test redundancy. Take vR7 out of the C5 VPLS, confirm that vCE5-2 stays reachable through vR8, then restore vR7. Compare the switch back with the `revert-time` behavior of the LDP VPLS lab.

7. Limit C5 MAC table to 200 entries on every PE. When the limit is reached, frames from new source MAC addresses must be dropped, not flooded.

> [!IMPORTANT]
> vMX has no tunnel services PIC. Configure `no-tunnel-services` in the VPLS instance, or the pseudowires will not come up.

> [!Verification]
```
show route table inet.3
show bgp neighbor 172.16.0.10 | match NLRI
show route table bgp.l2vpn.0
show route advertising-protocol bgp 172.16.0.10 table C5-vpls.l2vpn.0 detail
show vpls connections instance C5-vpls
show vpls connections instance C5-vpls extensive
show vpls mac-table instance C5-vpls
show route forwarding-table family vpls
```

> [!Tips]
> **Task 1 - underlay**
> - Each PE's `inet.3` should have a `/32` route to every other PE loopback. BGP VPLS routes are resolved in `inet.3`, so this also matters to vRR.

> **Task 2 - attachment circuits**
> - The VPLS units need an encapsulation that makes a VLAN unit part of a VPLS. Look for port-level encapsulation that allows a different encapsulation on each unit.
> - The CE side is already tagged. Check which VLAN IDs it uses (`show interfaces terse` on the CE).

> **Task 3 - BGP**
> - Look at how netlab configured the BGP families: at the group, or on each neighbor? A family set at a more specific level replaces all families from the level above, so check where yours ends up.
> - Adding a family resets the BGP session. Compare the NLRI lines of `show bgp neighbor` on both ends.

> **Task 4 - VPLS**
> - BGP VPLS has autodiscovery: the route target decides which PEs join the instance, and there is no neighbor list.
> - Each PE needs a site with an ID. Think about what the ID tells the other PEs, and what should happen when two PEs announce the same one.
> - A site can be marked as multihomed and given a preference. Which BGP attribute carries that preference?
> - Keep the per-VLAN learning from the LDP VPLS lab. Without it, vCE5-2 bridges both uplinks and loops a frame between VLAN 600 and 601 units on a PE.

> **Task 5 - VPLS state**
> - The legend at the top of `show vpls connections` explains every status code.
> - A BGP VPLS route is shown as `RD:site-ID:label-offset`. Look at `bgp.l2vpn.0` on vR1 and vRR.
> - A route reflector only reflects its best path for each prefix. Think about what makes two routes for site 2 different prefixes.

> **Task 6 - redundancy**
> - Ping from vCE5-1 to vCE5-2 during the test, and watch `show vpls connections` on vR8 and vR1.

> **Task 7 - MAC limits**
> - There is a limit for the whole instance and one per interface, and the per-interface limit can't be larger than the instance table.
> - By default, frames from unknown source MACs are flooded once the table is full.
