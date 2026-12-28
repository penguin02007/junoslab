# <Lab title>

# Diagram

![<Lab title> topology](NN-name.png)

| PE  | PE interface | CE     | Site | CE interface | CE loopback   |
|-----|--------------|--------|------|--------------|---------------|
| vR1 | ge-0/0/5     | vCE1-1 | S1   | ge-0/0/5     | 10.1.255.1/32 |
| vR8 | ge-0/0/5     | vCE1-2 | S2   | ge-0/0/5     | 10.1.255.2/32 |

| VLAN | Connection | PEs       | CE addresses                             |
|------|------------|-----------|------------------------------------------|
| 100  | S1 - S2    | vR1 - vR8 | vCE1-1 10.1.100.1/24, vCE1-2 10.1.100.2/24 |

The lab runs IS-IS, LDP and iBGP (AS 65000) in the core, with vRR reflecting routes to the PEs. The CEs are preconfigured (from `topology.yml` and `ce.j2`). Don't change the CEs.

# Tasks

1. Verify the MPLS underlay. Each PE must have an LDP label-switched path to the other PE loopbacks.

2. <Task with a checkable outcome: what must be up, what must ping.>

> [!IMPORTANT]
> <The one concept that trips people up.>

> [!Verification]
```
show ldp session
show route table inet.3
```

> [!Tips]
> **Task 1 - underlay**
> - <A hint that points at the concept, not the answer.>

> **Task 2 - <topic>**
> - <hint>

# Grading

`grade.py` checks Tasks 1 to N with show and ping commands only. Run it on the netlab host with the lab's multilab ID:

```
python3 grade.py --id <lab id>             # all tasks
python3 grade.py --id <lab id> --task 2    # selected tasks
python3 grade.py --id <lab id> -v          # include device output for failed checks
```

<What isn't graded.>
