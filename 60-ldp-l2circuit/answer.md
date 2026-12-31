# LDP-Signaled L2VPN (l2circuit) - Answer Key

| PE  | Loopback   | CE-facing port | Circuits (VC ID = VLAN)                                   |
|-----|------------|----------------|-----------------------------------------------------------|
| vR1 | 172.16.0.1 | ge-0/0/5       | 512 to vR8 (172.16.0.8), 513 to vR2 (172.16.0.2)          |
| vR8 | 172.16.0.8 | ge-0/0/5       | 512 to vR1 (172.16.0.1), 514 to vR2 (172.16.0.2)          |
| vR2 | 172.16.0.2 | ge-0/0/5       | 513 to vR1 (172.16.0.1), 514 to vR8 (172.16.0.8)          |

| CE     | Loopback      | Static routes to the remote CE loopbacks                |
|--------|---------------|---------------------------------------------------------|
| vCE4-1 | 10.4.255.1/32 | 10.4.255.2 via 10.4.12.2 (VLAN 512), 10.4.255.3 via 10.4.13.3 (VLAN 513) |
| vCE4-2 | 10.4.255.2/32 | 10.4.255.1 via 10.4.12.1 (VLAN 512), 10.4.255.3 via 10.4.23.3 (VLAN 514) |
| vCE4-3 | 10.4.255.3/32 | 10.4.255.1 via 10.4.13.1 (VLAN 513), 10.4.255.2 via 10.4.23.2 (VLAN 514) |

> [!NOTE]
> Validated on 2026-12-30 with netlab 26.09 and vJunos-router 23.4R2-S2.1: on a fresh lab `grade.py` passed 8 of 77 checks; after the final configuration below was pushed, it passed all 77 checks. Labels, MACs and timers will differ in your lab.

## Task 1: Verify underlay

Verify IS-IS level-1 adjacencies and LDP on the core links.

```
show isis adjacency
show ldp session
show route table inet.3 protocol ldp
ping mpls ldp 172.16.0.8 count 3
ping mpls ldp 172.16.0.2 count 3
```

* Every core link has an IS-IS adjacency and an `Operational` LDP session.
* On vR1, `inet.3` contains `172.16.0.2/32` and `172.16.0.8/32` as `[LDP/9]` routes. vR8 and vR2 have the matching routes; their paths to each other go through vR1.

## Task 2: Attachment circuits

`encapsulation flexible-ethernet-services` allows a different encapsulation on each unit. Without it, `encapsulation vlan-ccc` at port level would force every unit on the port to be `vlan-ccc`. `vlan-ccc` on a unit makes that VLAN a circuit cross-connect, and it is the encapsulation used for both LDP and BGP L2VPNs.

```
# vR1 - VLANs 512, 513
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 512 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 512 vlan-id 512
set interfaces ge-0/0/5 unit 513 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 513 vlan-id 513
```

```
# vR8 - VLANs 512, 514
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 512 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 512 vlan-id 512
set interfaces ge-0/0/5 unit 514 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 514 vlan-id 514
```

```
# vR2 - VLANs 513, 514
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 513 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 513 vlan-id 513
set interfaces ge-0/0/5 unit 514 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 514 vlan-id 514
```

```
show interfaces ge-0/0/5 terse
```

Each unit shows `ccc` as its protocol family.

## Task 3: l2circuits

LDP l2circuits use targeted LDP sessions between PE loopbacks to exchange the virtual circuit labels, so `lo0.0` must be an LDP interface on every PE.

Each circuit is configured under `protocols l2circuit` with the remote PE loopback as the neighbor, the local interface, and a `virtual-circuit-id` that matches on both ends.

```
# vR1
set protocols ldp interface lo0.0
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.512 virtual-circuit-id 512
set protocols l2circuit neighbor 172.16.0.2 interface ge-0/0/5.513 virtual-circuit-id 513
```

```
# vR8
set protocols ldp interface lo0.0
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.512 virtual-circuit-id 512
set protocols l2circuit neighbor 172.16.0.2 interface ge-0/0/5.514 virtual-circuit-id 514
```

```
# vR2
set protocols ldp interface lo0.0
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.513 virtual-circuit-id 513
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.514 virtual-circuit-id 514
```

### Verification - PEs

```
show ldp neighbor
show l2circuit connections
```

* `show ldp neighbor` lists the two remote PE loopbacks on interface `lo0.0`: these are the extended (targeted) LDP neighbors.
* `show l2circuit connections` lists two neighbors, each with one circuit such as `ge-0/0/5.512(vc 512)`, of type `rmt` and status `Up`. Each circuit shows `Negotiated control-word: Yes`, an incoming and an outgoing label, and `Encapsulation: VLAN`.

### Verification - CEs

```
# vCE4-1
ping 10.4.12.2 count 3
ping 10.4.13.3 count 3
ping 10.4.255.2 source 10.4.255.1 count 3
ping 10.4.255.3 source 10.4.255.1 count 3
```

```
# vCE4-2
ping 10.4.12.1 count 3
ping 10.4.23.3 count 3
ping 10.4.255.1 source 10.4.255.2 count 3
ping 10.4.255.3 source 10.4.255.2 count 3
```

```
# vCE4-3
ping 10.4.13.1 count 3
ping 10.4.23.2 count 3
ping 10.4.255.1 source 10.4.255.3 count 3
ping 10.4.255.2 source 10.4.255.3 count 3
```

All pings must succeed. Each VLAN is a separate point-to-point circuit. For example vCE4-1 cannot reach 10.4.23.0/24. The loopback pings follow the CE static routes: vCE4-1 reaches 10.4.255.2 over VC 512 and 10.4.255.3 over VC 513. Use `source`: without it the CE sends from its VLAN address, and the test no longer proves that the remote CE routes back to the loopback.

### Common mistakes

| Symptom | Cause |
|---------|-------|
| No targeted LDP neighbor; circuit status `OL` (no outgoing label) | `protocols ldp interface lo0.0` missing on one of the PEs |
| Circuit status `OL` while the targeted LDP session is up | `virtual-circuit-id` differs between the two ends |
| Circuit status `OL`; `show l2circuit connections` lists a neighbor that isn't a PE loopback (for example `172.0.16.1`) | Mistyped `neighbor` address under `protocols l2circuit`. No targeted LDP session can form to it, so no label arrives |
| Circuit status `NC` (interface encapsulation not CCC/TCC) | `encapsulation vlan-ccc` missing on the unit |
| Circuit status `VM` (VLAN ID mismatch) | The units at the two ends use different VLAN IDs |
| Commit error on ge-0/0/5 | Old units left on the port, or `encapsulation vlan-ccc` on a unit without `flexible-ethernet-services` on the port |

## Task 4: Labels and MTU

### Labels before the change

```
# vR1
show l2circuit connections
show ldp database session 172.16.0.8 l2circuit extensive
```

```
# vR8
show l2circuit connections
show ldp database session 172.16.0.1 l2circuit extensive
```

* On vR1, the **output** label database to 172.16.0.8 has the label vR1 advertised for `L2CKT CtrlWord VLAN VC 512`. That is vR1's **incoming** label in `show l2circuit connections`.
* vR8 receives that label in its **input** label database from 172.16.0.1 and uses it as its **outgoing** label for VC 512. The reverse is true for the label vR8 advertises.
* Label values are allocated dynamically, so yours will differ, but vR1's incoming label must equal vR8's outgoing label for VC 512, and the other way round.
* Negotiated parameters, which must match on both ends:
  - `CtrlWord` in the prefix and `Negotiated control-word: Yes`: the control word is in use.
  - `MTU: 1500`. Task 2 deleted ge-0/0/5 and rebuilt it without an `mtu` statement, so the port uses the default. On a `flexible-vlan-tagging` port Junos adds room for two VLAN tags to the default 1514, so `show interfaces ge-0/0/5` reports `MTU: 1522`. The l2circuit MTU signaled in LDP is the interface MTU minus 22 bytes: the 14-byte Ethernet header and the two 4-byte VLAN tags. 1522 - 14 - 4 - 4 = 1500, the payload a CE can send.
  - `Requested VLAN ID: 512`.

### Jumbo MTU on vR1

```
# vR1
set interfaces ge-0/0/5 mtu 9192
commit
run show l2circuit connections
```

**What happens and why:** vR1 now advertises MTU 9170 (9192 - 22) in its label mappings for VC 512 and VC 513, while vR8 and vR2 still advertise 1500. Both ends of an l2circuit must signal the same MTU, so both circuits go down with status `MM` (MTU mismatch) on all three PEs. vCE4-1 loses VLANs 512 and 513 and both remote loopbacks. VC 514 (vR8 - vR2) isn't affected, because neither of its PEs changed.

```
# vR1
show ldp database session 172.16.0.8 l2circuit extensive
```

The input and output label databases now show different MTU values for VC 512:

```
Input label database, 172.16.0.1:0--172.16.0.8:0
 299904      L2CKT CtrlWord VLAN VC 512
            MTU: 1500 Requested VLAN ID: 512 ...
Output label database, 172.16.0.1:0--172.16.0.8:0
 299840      L2CKT CtrlWord VLAN VC 512
            MTU: 9170 Requested VLAN ID: 512 ...
```

* **Output (vR1 advertises):** 9192 - 14 (Ethernet header) - 4 - 4 (two VLAN tags) = **9170**.
* **Input (vR8 advertises):** 1522 - 14 - 4 - 4 = **1500**.

Label values will differ in your lab; the MTU values won't.

### Fix with ignore-mtu-mismatch on vR1 and its remote PEs

Each PE compares the MTU it receives with its own and refuses the circuit on a mismatch. vR1 sees the mismatch, and so do vR8 and vR2. The option is needed on both ends of each affected circuit.

```
# vR1
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.512 ignore-mtu-mismatch
set protocols l2circuit neighbor 172.16.0.2 interface ge-0/0/5.513 ignore-mtu-mismatch
```

```
# vR8 - remote PE of vR1 for VC 512
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.512 ignore-mtu-mismatch
```

```
# vR2 - remote PE of vR1 for VC 513
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.513 ignore-mtu-mismatch
```

If you add `ignore-mtu-mismatch` on vR1 only, vR1 shows VC 512 and VC 513 as `Up`, but vR8 and vR2 still show `MM`, and vCE4-1 still can't ping.

```
show l2circuit connections
```

VC 512 and VC 513 return to `Up`, and the CE pings from Task 3 succeed again. The label mappings still carry 9170 from vR1 and 1500 from the others: the option only stops the PEs from comparing them. It doesn't make the far end accept bigger frames: a frame from vCE4-1 that is larger than vR8's or vR2's CE-facing MTU still can't be delivered to that site.

The other way to fix it is the per-circuit `mtu` option on vR1, for example `set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.512 mtu 1500`, so vR1 advertises the same MTU as its neighbors. The task asks for `ignore-mtu-mismatch`.

## Final configuration

```
# vR1
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 mtu 9192
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 512 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 512 vlan-id 512
set interfaces ge-0/0/5 unit 513 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 513 vlan-id 513
set protocols ldp interface lo0.0
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.512 virtual-circuit-id 512
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.512 ignore-mtu-mismatch
set protocols l2circuit neighbor 172.16.0.2 interface ge-0/0/5.513 virtual-circuit-id 513
set protocols l2circuit neighbor 172.16.0.2 interface ge-0/0/5.513 ignore-mtu-mismatch
```

```
# vR8
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 512 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 512 vlan-id 512
set interfaces ge-0/0/5 unit 514 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 514 vlan-id 514
set protocols ldp interface lo0.0
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.512 virtual-circuit-id 512
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.512 ignore-mtu-mismatch
set protocols l2circuit neighbor 172.16.0.2 interface ge-0/0/5.514 virtual-circuit-id 514
```

```
# vR2
delete interfaces ge-0/0/5
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 513 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 513 vlan-id 513
set interfaces ge-0/0/5 unit 514 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 514 vlan-id 514
set protocols ldp interface lo0.0
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.513 virtual-circuit-id 513
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.513 ignore-mtu-mismatch
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.514 virtual-circuit-id 514
```
