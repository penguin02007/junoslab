# <Lab title> - Answer Key

| PE  | Loopback   | CE-facing port | <service IDs> |
|-----|------------|----------------|---------------|
| vR1 | 172.16.0.1 | ge-0/0/5       |               |
| vR8 | 172.16.0.8 | ge-0/0/5       |               |

> [!NOTE]
> Validated on <YYYY-MM-DD> with netlab <version> and vJunos-router <version>. <Parts not validated yet.> Labels, MACs and timers will differ in your lab.

## Task 1: Verify underlay

```
show isis adjacency
show ldp session
show route table inet.3 protocol ldp
```

* <What the output must show.>

## Task 2: <topic>

<Why: one or two paragraphs.>

```
# vR1
set ...
```

```
# vR8
set ...
```

### Verification

```
show ...
```

* <What the output must show.>

### Common mistakes

| Symptom | Cause |
|---------|-------|
|         |       |

## Final configuration

```
# vR1
set ...
```

```
# vR8
set ...
```
