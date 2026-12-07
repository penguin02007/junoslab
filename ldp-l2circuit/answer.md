# LDP-Signaled L2VPN (l2circuit) - Answer Key

| PE  | Loopback   | CE-facing port | Circuits (VC ID = VLAN)                                   |
|-----|------------|----------------|-----------------------------------------------------------|
| vR1 | 172.16.0.1 | ge-0/0/5       | 512 to vR8 (172.16.0.8), 513 to vR7 (172.16.0.7)          |
| vR8 | 172.16.0.8 | ge-0/0/5       | 512 to vR1 (172.16.0.1), 514 to vR7 (172.16.0.7)          |
| vR7 | 172.16.0.7 | ge-0/0/5       | 513 to vR1 (172.16.0.1), 514 to vR8 (172.16.0.8)          |

## Task 1: Verify underlay

Verify IS-IS level-1 adjacencies and LDP on the core links.

```
show isis adjacency
show ldp session
show route table inet.3 protocol ldp
ping mpls ldp 172.16.0.7 count 3
```

* Every core link has an IS-IS adjacency and an `Operational` LDP session.
* On vR1, `inet.3` contains `172.16.0.7/32` and `172.16.0.8/32` as `[LDP/9]` routes. vR8 and vR7 have the matching routes.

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
# vR7 - VLANs 513, 514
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
set protocols l2circuit neighbor 172.16.0.7 interface ge-0/0/5.513 virtual-circuit-id 513
```

```
# vR8
set protocols ldp interface lo0.0
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.512 virtual-circuit-id 512
set protocols l2circuit neighbor 172.16.0.7 interface ge-0/0/5.514 virtual-circuit-id 514
```

```
# vR7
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
```

```
# vCE4-2
ping 10.4.12.1 count 3
ping 10.4.23.3 count 3
```

```
# vCE4-3
ping 10.4.13.1 count 3
ping 10.4.23.2 count 3
```

All pings must succeed. Each VLAN is a separate point-to-point circuit. For example vCE4-1 cannot reach 10.4.23.0/24.

### Common mistakes

| Symptom | Cause |
|---------|-------|
| No targeted LDP neighbor; circuit status `OL` (no outgoing label) | `protocols ldp interface lo0.0` missing on one of the PEs |
| Circuit status `OL` while the targeted LDP session is up | `virtual-circuit-id` differs between the two ends |
| Circuit status `OL`; `show l2circuit connections` lists a neighbor that isn't a PE loopback (for example `172.0.16.1`) | Mistyped `neighbor` address under `protocols l2circuit`. No targeted LDP session can form to it, so no label arrives |
| Circuit status `NC` (interface encapsulation not CCC/TCC) | `encapsulation vlan-ccc` missing on the unit |
| Circuit status `VM` (VLAN ID mismatch) | The units at the two ends use different VLAN IDs |
| Commit error on ge-0/0/5 | Old units left on the port, or `encapsulation vlan-ccc` on a unit without `flexible-ethernet-services` on the port |

## Task 4: Labels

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
  - `MTU: 1492`. netlab sets `mtu 1514` on ge-0/0/5. The l2circuit MTU signaled in LDP is the interface MTU minus 22 bytes: the 14-byte Ethernet header and two 4-byte VLAN tags (a `flexible-vlan-tagging` port allows two). 1514 - 14 - 4 - 4 = 1492.
  - `Requested VLAN ID: 512`.

## Task 5: MTU mismatch

```
# vR8
set interfaces ge-0/0/5 mtu 2000
commit
run show l2circuit connections
```

**What happens and why:** vR8 advertises a larger MTU in its label mappings for VC 512 and VC 514, (1978) while vR1 and vR7 still advertise 1492. Both ends of an l2circuit must signal the same MTU, so both circuits go down with status `MM` (MTU mismatch), and vCE4-2 loses connectivity on VLANs 512 and 514. VC 513 (vR1 - vR7) isn't affected.

```
show ldp database session 172.16.0.1 l2circuit extensive
```

On vR8 this shows the different MTU values in the input and output label databases for VC 512:

```
Input label database, 172.16.0.8:0--172.16.0.1:0
 299904      L2CKT CtrlWord VLAN VC 512
            MTU: 1492 Requested VLAN ID: 512 ...
Output label database, 172.16.0.8:0--172.16.0.1:0
 299840      L2CKT CtrlWord VLAN VC 512
            MTU: 1978 Requested VLAN ID: 512 ...
```

* **Output (vR8 advertises):** 2000 - 14 (Ethernet header) - 4 - 4 (two VLAN tags) = **1978**.
* **Input (vR1 advertises):** 1514 - 14 - 4 - 4 = **1492**.

Label values will differ in your lab; the MTU values won't.

If you add `ignore-mtu-mismatch` on vR8 only, vR8 shows VC 512 and VC 514 as `Up`, but vR1 and vR7 still show `MM`, and vCE4-2 still can't ping. Each PE checks the MTU on its own, so both ends need the option.

**Fix without changing the interface MTU:** tell the PEs to ignore the MTU mismatch, on both ends of each affected circuit:

```
# vR8
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.512 ignore-mtu-mismatch
set protocols l2circuit neighbor 172.16.0.7 interface ge-0/0/5.514 ignore-mtu-mismatch
```

```
# vR1
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.512 ignore-mtu-mismatch
```

```
# vR7
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.514 ignore-mtu-mismatch
```

Alternatively, make vR8 advertise the same MTU as its neighbors with the per-circuit `mtu` option, for example `set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.512 mtu 1500`.

```
show l2circuit connections
```

VC 512 and VC 514 return to `Up`, and the CE pings from Task 3 succeed again.

## Final configuration

```
# vR1
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 512 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 512 vlan-id 512
set interfaces ge-0/0/5 unit 513 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 513 vlan-id 513
set protocols ldp interface lo0.0
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.512 virtual-circuit-id 512
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.512 ignore-mtu-mismatch
set protocols l2circuit neighbor 172.16.0.7 interface ge-0/0/5.513 virtual-circuit-id 513
```

```
# vR8
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 mtu 2000
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 512 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 512 vlan-id 512
set interfaces ge-0/0/5 unit 514 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 514 vlan-id 514
set protocols ldp interface lo0.0
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.512 virtual-circuit-id 512
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.512 ignore-mtu-mismatch
set protocols l2circuit neighbor 172.16.0.7 interface ge-0/0/5.514 virtual-circuit-id 514
set protocols l2circuit neighbor 172.16.0.7 interface ge-0/0/5.514 ignore-mtu-mismatch
```

```
# vR7
set interfaces ge-0/0/5 flexible-vlan-tagging
set interfaces ge-0/0/5 encapsulation flexible-ethernet-services
set interfaces ge-0/0/5 unit 513 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 513 vlan-id 513
set interfaces ge-0/0/5 unit 514 encapsulation vlan-ccc
set interfaces ge-0/0/5 unit 514 vlan-id 514
set protocols ldp interface lo0.0
set protocols l2circuit neighbor 172.16.0.1 interface ge-0/0/5.513 virtual-circuit-id 513
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.514 virtual-circuit-id 514
set protocols l2circuit neighbor 172.16.0.8 interface ge-0/0/5.514 ignore-mtu-mismatch
```
