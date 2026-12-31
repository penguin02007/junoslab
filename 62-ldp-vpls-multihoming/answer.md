# LDP-Signaled VPLS with a Dual-Homed Site - Answer Key

| PE  | Loopback   | CE-facing port | Site       | VPLS neighbors                                        |
|-----|------------|----------------|------------|-------------------------------------------------------|
| vR1 | 172.16.0.1 | ge-0/0/5       | S1         | 172.16.0.2, 172.16.0.7 (backup 172.16.0.8)            |
| vR2 | 172.16.0.2 | ge-0/0/5       | S3         | 172.16.0.1, 172.16.0.7 (backup 172.16.0.8)            |
| vR7 | 172.16.0.7 | ge-0/0/5       | S2 primary | 172.16.0.1, 172.16.0.2                                |
| vR8 | 172.16.0.8 | ge-0/0/5       | S2 backup  | 172.16.0.1, 172.16.0.2                                |

> [!NOTE]
> Validated on 2026-12-31 with netlab 26.09 and vJunos-router 23.4R2-S2.1: on a fresh lab `grade.py` passed 4 of 89 checks; after the final configuration below was pushed, it passed all 89 checks. Both MAC limits of Task 6 were also tested with 300 source MACs per site. Task 5 (redundancy test) wasn't repeated in this run. Labels, MACs and timers will differ in your lab.

## Task 1: Verify underlay

```
show isis adjacency
show ldp session
show route table inet.3 protocol ldp
ping mpls ldp 172.16.0.7 count 3
```

* Every core link has an IS-IS adjacency and an `Operational` LDP session.
* On vR1, `inet.3` contains `172.16.0.2/32`, `172.16.0.7/32` and `172.16.0.8/32` as `[LDP/9]` routes. The other PEs have the matching routes.

## Task 2: Attachment circuits

`encapsulation flexible-ethernet-services` allows a different encapsulation on each unit. `vlan-vpls` on a unit makes that VLAN a VPLS attachment circuit.

The same configuration goes on all four PEs:

```
# vR1, vR2, vR7, vR8
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 700 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 700 vlan-id 700
set interfaces ge-0/0/5 unit 701 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 701 vlan-id 701
```

```
show interfaces ge-0/0/5 terse
```

Each unit shows `vpls` as its protocol family.

## Task 3: LDP VPLS `C6-vpls`

* `lo0.0` must be an LDP interface, so the PEs can form targeted LDP sessions to each other's loopbacks. Those sessions carry the FEC 128 pseudowire labels.
* `vlan-id all` creates a separate learning domain for each VLAN in the instance, so VLAN 700 and VLAN 701 keep separate MAC tables.
* `encapsulation-type ethernet-vlan` signals the VLAN tag in the pseudowire (VC type 4). The default is `ethernet` (VC type 5). It must match on every PE.
* `no-tunnel-services` makes the instance use label-switched interfaces (`lsi`), one for each remote PE.

### Dual-homing without loops

vCE6-2 bridges its two uplinks. If vR7 and vR8 both had working pseudowires, a broadcast from vCE6-1 would reach vCE6-2 through both of them. vCE6-2 would forward each copy out of its other uplink, back into the VPLS, so CEs would get duplicate frames and see their MACs move between ports.

LDP VPLS has no site preference, so the choice is made on the **remote** PEs, vR1 and vR2: vR7 is the neighbor and vR8 is its `backup-neighbor`. A remote PE signals a pseudowire to vR8 only while vR7 is down, so only one of the two S2 PEs forwards at any time. `revert-time 60` makes the remote PEs wait 60 seconds before they move back to vR7 after it recovers.

vR7 and vR8 need no multihoming configuration, and are **not** neighbors of each other.

```
# vR1 - 172.16.0.1
set protocols ldp interface lo0.0
set routing-instances C6-vpls instance-type vpls
set routing-instances C6-vpls vlan-id all
set routing-instances C6-vpls interface ge-0/0/5.700
set routing-instances C6-vpls interface ge-0/0/5.701
set routing-instances C6-vpls protocols vpls no-tunnel-services
set routing-instances C6-vpls protocols vpls encapsulation-type ethernet-vlan
set routing-instances C6-vpls protocols vpls vpls-id 700
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.2
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.7 backup-neighbor 172.16.0.8
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.7 revert-time 60
```

```
# vR2 - 172.16.0.2
set protocols ldp interface lo0.0
set routing-instances C6-vpls instance-type vpls
set routing-instances C6-vpls vlan-id all
set routing-instances C6-vpls interface ge-0/0/5.700
set routing-instances C6-vpls interface ge-0/0/5.701
set routing-instances C6-vpls protocols vpls no-tunnel-services
set routing-instances C6-vpls protocols vpls encapsulation-type ethernet-vlan
set routing-instances C6-vpls protocols vpls vpls-id 700
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.1
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.7 backup-neighbor 172.16.0.8
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.7 revert-time 60
```

```
# vR7 - 172.16.0.7 (S2 primary)
set protocols ldp interface lo0.0
set routing-instances C6-vpls instance-type vpls
set routing-instances C6-vpls vlan-id all
set routing-instances C6-vpls interface ge-0/0/5.700
set routing-instances C6-vpls interface ge-0/0/5.701
set routing-instances C6-vpls protocols vpls no-tunnel-services
set routing-instances C6-vpls protocols vpls encapsulation-type ethernet-vlan
set routing-instances C6-vpls protocols vpls vpls-id 700
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.1
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.2
```

```
# vR8 - 172.16.0.8 (S2 backup)
set protocols ldp interface lo0.0
set routing-instances C6-vpls instance-type vpls
set routing-instances C6-vpls vlan-id all
set routing-instances C6-vpls interface ge-0/0/5.700
set routing-instances C6-vpls interface ge-0/0/5.701
set routing-instances C6-vpls protocols vpls no-tunnel-services
set routing-instances C6-vpls protocols vpls encapsulation-type ethernet-vlan
set routing-instances C6-vpls protocols vpls vpls-id 700
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.1
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.2
```

### Verification - PEs

```
show ldp neighbor
show vpls connections instance C6-vpls
show vpls mac-table instance C6-vpls
show route forwarding-table family vpls
```

* After the CE pings, the MAC table on vR1 has entries for each VLAN separately: the vCE6-1 MAC on `ge-0/0/5.700` / `.701`, and the vCE6-2 and vCE6-3 MACs on the `lsi` interfaces to vR7 and vR2.
* The `default` destination in `show route forwarding-table family vpls` is used for BUM frames, which are flooded to every interface in the instance.

### Verification - CEs

```
# vCE6-1
ping 10.6.70.2 count 3
ping 10.6.70.3 count 3
ping 10.6.71.2 count 3
ping 10.6.71.3 count 3
```

Repeat from vCE6-2 and vCE6-3. All pings must succeed, and there must be no duplicate replies (`DUP!`).

### Common mistakes

| Symptom | Cause |
|---------|-------|
| No targeted LDP neighbor; connections `OL` everywhere | `protocols ldp interface lo0.0` missing |
| Connections `NP` (interface h/w not present) and no `lsi` interfaces created | `no-tunnel-services` missing (vMX has no tunnel PIC) |
| Connection `OL` to one PE while its targeted LDP session is up | `vpls-id` differs between the two PEs |
| Connection `OL` on one end only, for example vR7 to vR1 | The far end doesn't list this PE as a `neighbor` (or `backup-neighbor`), so it never advertises a label. Make the neighbor lists match the table at the top |
| Connection `EM` (encapsulation mismatch) | `encapsulation-type ethernet-vlan` set on one PE but not the other |
| Commit error on the instance | Units without `vlan-vpls` |
| Pseudowires `Up` but CE pings fail; thousands of pps in on ge-0/0/5.701 and out on ge-0/0/5.700 of vR7 and vR8; remote CE MACs learned on a PE's local interface | `vlan-id all` missing. The instance still commits, but both VLAN units share one flooding domain, so each PE floods frames between its local VLAN 700 and 701 units. vCE6-2 bridges both uplinks, which closes a loop through vR7 and vR8 |
| `DUP!` pings, MACs moving on vCE6-2 (`show bridge mac-table`) | vR8 configured as a regular neighbor (no `backup-neighbor`) on vR1 or vR2, or vR7 and vR8 configured as neighbors of each other |

## Task 4: Pseudowire state

```
# vR1
show vpls connections instance C6-vpls
show ldp database l2circuit session 172.16.0.7
show ldp database l2circuit session 172.16.0.8
```

```
# vR8
show vpls connections instance C6-vpls extensive
show ldp database l2circuit session 172.16.0.1
```

**vR1's neighbors:**

* 172.16.0.2 and 172.16.0.7: `Up`. Labels are exchanged in both directions for `L2CKT NoCtrlWord VLAN VC 700`. `VLAN` is the `ethernet-vlan` encapsulation, and VPLS does not use a control word.
* 172.16.0.8: `BK` (backup connection). vR8 is the backup of vR7, and vR7 is up.

**vR8's neighbors:** 172.16.0.1 and 172.16.0.2 are `OL` (no outgoing label). vR8 has advertised its labels for VC 700, but vR1 and vR2 have not sent one back.

**Label databases:**

* On vR1, the **input** database from 172.16.0.8 has a label for VC 700: vR8 lists vR1 as a regular neighbor, so it advertises a label.
* On vR1, the **output** database to 172.16.0.8 has **no** label for VC 700. vR1 withholds its label from a backup neighbor while the primary is up. Without that label, vR8 has no way to send traffic to vR1, which is the `OL` status on vR8.
* Label values are allocated dynamically, so yours will differ. On every `Up` pseudowire, the incoming label on one PE equals the outgoing label on the other.

**Why vR7 and vR8 must not be neighbors:** vR8's only working pseudowire would then be to vR7. A broadcast from vCE6-2 out of ge-0/0/5 reaches vR7, which floods it to its local interface and all its pseudowires, including the one to vR8. vR8 floods it out of its local interface, back to vCE6-2 on ge-0/0/6. vCE6-2 bridges it out of ge-0/0/5 to vR7, and the frame keeps circulating. Split horizon does not help, because the loop goes through local interfaces, not from one pseudowire to another.

## Task 5: Redundancy test

```
# vR7
deactivate routing-instances C6-vpls
commit
```

```
# vR8
show vpls connections instance C6-vpls extensive
```

```
# vR1
show vpls connections instance C6-vpls
```

```
# vCE6-1
ping 10.6.70.2 count 5
```

* vR1 and vR2 lose vR7 and now advertise their labels to vR8.
* On vR8, 172.16.0.1 and 172.16.0.2 move from `OL` to `Up`. On vR1, 172.16.0.8 moves from `BK` to `Up`.
* vCE6-2 is reached through its ge-0/0/6 uplink. A ping might drop while vCE6-2 learns the remote MACs on its other uplink.

```
# vR7
rollback 1
commit
```

* vR7's pseudowires to vR1 and vR2 come back.
* vR1 and vR2 keep using vR8 for 60 seconds (`revert-time`), then move back to vR7. vR8 returns to `BK` on vR1 and vR2, and to `OL` on vR8.

## Task 6: MAC table control for each site

vCE6-2 connects to vR7 and vR8, so its limit goes on the two attachment circuit units of those PEs:

```
# vR7, vR8
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.700 interface-mac-limit 100
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.700 interface-mac-limit packet-action drop
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.701 interface-mac-limit 100
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.701 interface-mac-limit packet-action drop
```

vCE6-3 connects to vR2 only, where the limit is on the MAC table of the instance:

```
# vR2
set routing-instances C6-vpls protocols vpls mac-table-size 200
set routing-instances C6-vpls protocols vpls mac-table-size packet-action drop
set routing-instances C6-vpls protocols vpls interface-mac-limit 200
```

The default interface limit is 1024, and Junos won't commit an interface limit larger than the MAC table. Without `interface-mac-limit 200`, the commit fails with:

```
Interface mac limit (1024) is more than the mac table size (200) for C6-vpls
```

vCE6-1 connects to vR1 only, which gets no limit but a longer aging time:

```
# vR1
set routing-instances C6-vpls protocols vpls mac-table-aging-time 600
```

`mac-table-aging-time` counts from the last frame received from a MAC. When it runs out, the PE removes the MAC, and floods frames to that host until it sends again. The default is 300 seconds. The timer applies to the whole instance on this PE. The other PEs keep their own timers.

The two limits have a different scope:

| | vCE6-2: `interface <name> interface-mac-limit` | vCE6-3: `mac-table-size` |
|---|---|---|
| Counts | MACs learned on that attachment circuit | every MAC in the instance on this PE, for both VLANs, from the attachment circuits and the pseudowires |
| When reached | new MACs on that attachment circuit are dropped | new MACs from any site are dropped on this PE |
| Not affected | the other VLAN, and the other sites | the other PEs: S1 and S2 still reach each other |

* `packet-action drop` drops frames from a new source MAC once the limit is reached. Without it the frames are still forwarded, but the MAC isn't learned. MACs that are already in the table keep working in both cases.
* Each unit carries one VLAN, so vCE6-2 can have 100 MACs in VLAN 700 and 100 in VLAN 701. The 200 entries on vR2 are shared by both VLANs and all sites.
* A full table on vR2 cuts both ways: a new host at S1 or S2 can't reach vCE6-3 either, because vR2 drops its frames when they arrive on the pseudowire. That is why `mac-table-size` isn't used for vCE6-2.
* vR8 needs the same limit as vR7, or vCE6-2 is unlimited after a switch to the backup.
* vCE6-2 bridges its two uplinks, so vR8 can also learn MACs of S1 and S3 on ge-0/0/5 while it is the backup. They count towards its limit.

```
show vpls mac-table instance C6-vpls count
show l2-learning instance detail C6-vpls
show l2-learning interface
```

* On vR1, `show l2-learning instance detail` lists `mac age: 600000` (milliseconds).
* On vR2, it lists a MAC limit of 200 (the default is 5120).
* On vR7 and vR8, `show l2-learning interface` lists a MAC limit of 100 and the flag `AD` (packet action drop) for ge-0/0/5.700 and ge-0/0/5.701.
* The counts stay well under the limits, so all pings from Task 3 still succeed.

In the validation run, with more than 100 MACs in VLAN 700 at vCE6-2 and vR2's table full, vR7 held 100 MACs on ge-0/0/5.700 and vR2 held 200 in total. A new host at S1 could then reach S2 but not S3. A limit takes a moment to act: in a fast burst, some frames above it still get through.

| Symptom | Cause |
|---|---|
| New hosts at S1 or S3 can't reach S2 when vCE6-2 has many hosts | `mac-table-size` used on vR7 or vR8 instead of the interface limit |
| Commit fails with `Interface mac limit (1024) is more than the mac table size (200)` | The instance's `interface-mac-limit` is still at its default |
| Frames from new MACs are still forwarded above the limit | `packet-action drop` missing |

## Final configuration

```
# vR1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 700 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 700 vlan-id 700
set interfaces ge-0/0/5 unit 701 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 701 vlan-id 701
set protocols ldp interface lo0.0
set routing-instances C6-vpls instance-type vpls
set routing-instances C6-vpls vlan-id all
set routing-instances C6-vpls interface ge-0/0/5.700
set routing-instances C6-vpls interface ge-0/0/5.701
set routing-instances C6-vpls protocols vpls no-tunnel-services
set routing-instances C6-vpls protocols vpls encapsulation-type ethernet-vlan
set routing-instances C6-vpls protocols vpls vpls-id 700
set routing-instances C6-vpls protocols vpls mac-table-aging-time 600
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.2
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.7 backup-neighbor 172.16.0.8
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.7 revert-time 60
```

```
# vR2
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 700 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 700 vlan-id 700
set interfaces ge-0/0/5 unit 701 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 701 vlan-id 701
set protocols ldp interface lo0.0
set routing-instances C6-vpls instance-type vpls
set routing-instances C6-vpls vlan-id all
set routing-instances C6-vpls interface ge-0/0/5.700
set routing-instances C6-vpls interface ge-0/0/5.701
set routing-instances C6-vpls protocols vpls no-tunnel-services
set routing-instances C6-vpls protocols vpls encapsulation-type ethernet-vlan
set routing-instances C6-vpls protocols vpls vpls-id 700
set routing-instances C6-vpls protocols vpls mac-table-size 200
set routing-instances C6-vpls protocols vpls mac-table-size packet-action drop
set routing-instances C6-vpls protocols vpls interface-mac-limit 200
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.1
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.7 backup-neighbor 172.16.0.8
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.7 revert-time 60
```

```
# vR7
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 700 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 700 vlan-id 700
set interfaces ge-0/0/5 unit 701 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 701 vlan-id 701
set protocols ldp interface lo0.0
set routing-instances C6-vpls instance-type vpls
set routing-instances C6-vpls vlan-id all
set routing-instances C6-vpls interface ge-0/0/5.700
set routing-instances C6-vpls interface ge-0/0/5.701
set routing-instances C6-vpls protocols vpls no-tunnel-services
set routing-instances C6-vpls protocols vpls encapsulation-type ethernet-vlan
set routing-instances C6-vpls protocols vpls vpls-id 700
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.700 interface-mac-limit 100
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.700 interface-mac-limit packet-action drop
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.701 interface-mac-limit 100
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.701 interface-mac-limit packet-action drop
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.1
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.2
```

```
# vR8
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 700 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 700 vlan-id 700
set interfaces ge-0/0/5 unit 701 encapsulation vlan-vpls
set interfaces ge-0/0/5 unit 701 vlan-id 701
set protocols ldp interface lo0.0
set routing-instances C6-vpls instance-type vpls
set routing-instances C6-vpls vlan-id all
set routing-instances C6-vpls interface ge-0/0/5.700
set routing-instances C6-vpls interface ge-0/0/5.701
set routing-instances C6-vpls protocols vpls no-tunnel-services
set routing-instances C6-vpls protocols vpls encapsulation-type ethernet-vlan
set routing-instances C6-vpls protocols vpls vpls-id 700
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.700 interface-mac-limit 100
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.700 interface-mac-limit packet-action drop
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.701 interface-mac-limit 100
set routing-instances C6-vpls protocols vpls interface ge-0/0/5.701 interface-mac-limit packet-action drop
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.1
set routing-instances C6-vpls protocols vpls neighbor 172.16.0.2
```
