# junoslab: lab standards

Containerized Junos labs built with netlab (containerlab provider, vJunos-router). Each lab is a
self-contained folder that students run, configure and grade. Follow these rules for every new lab
and whenever an existing lab is changed. Start new labs from a copy of `_template/`.

## Lab layout

```
NN-name/                 e.g. 60-ldp-l2circuit
  topology.yml           netlab topology: the source of truth
  ce.j2                  CE configuration template(s), applied with `config: [ ce ]`
  readme.md              student-facing tasks
  answer.md              answer key
  grade.py               automated grader
  NN-name.drawio         diagram source
  NN-name.png            diagram export, embedded in readme.md
  <node>-end.conf        optional: final configs pulled with scripts/get_junos_config.sh
```

- New and renamed labs use an `NN-` numeric prefix. The diagram files use the folder name.
- When a lab is renamed, update every reference to the old name (`grep -r` the repo).

## topology.yml is the source of truth

- The readme, answer, diagram and grader follow `topology.yml`, never the other way round. When they
  disagree, fix the readme, answer, diagram or grader.
- Header comment: what the lab is, which nodes are PEs, P and RR, which customers and sites exist, and
  what is preconfigured versus left for the tasks.
- Set addresses in the topology wherever netlab can (node `loopback.ipv4`, link `ipv4`) rather than
  in templates, so `netlab inspect` shows them.
- CEs are preconfigured (topology plus `ce.j2`) and students must not change them. Tasks are done on
  the PEs. If a requirement needs CE behaviour (tagged and untagged traffic, loopbacks, static
  routes), build it into the CE template.
- Give each CE a loopback when the lab needs end-to-end tests beyond the attachment subnet.
- Check a changed topology with `netlab create` in a scratch directory before committing.

## readme.md

Sections, in this order:

1. `# <Lab title>`
2. `# Diagram`: the PNG, then tables for the PE/CE attachments (interfaces, sites, CE loopbacks) and
   for the VLANs or circuits with their CE addresses. One short paragraph on the core and on what is
   preconfigured, including "Don't change the CEs".
3. `# Tasks`: numbered. Each task states a checkable outcome (what must ping, what must be up), not
   just "configure X". Each requirement in a task must be gradable or explicitly marked as not graded.
4. `> [!IMPORTANT]` (optional): the one concept that trips people up.
5. `> [!Verification]`: the show commands used across the lab.
6. `> [!Tips]`: a `> **Task N - topic**` block for each task. Hints point at the concept, not the
   answer.
7. `# Grading`: how to run `grade.py` and what isn't graded.

Write all lab text in our own words. Workbooks and vendor courseware are not to be copied.

## answer.md

- `# <Lab title> - Answer Key`, then a summary table (PEs, loopbacks, interfaces, IDs).
- A `> [!NOTE]` with the validation status: the date, netlab version and Junos version it was
  validated on, and which parts aren't validated yet.
- `## Task N: <topic>` for each task, with:
  - configuration in `set` format, in one code block per node, headed `# vR1` (or
    `# vR8 - remote PE of vR1 for VC 512` when the role matters)
  - the verification commands and what the output must show
  - an explanation of why, with the arithmetic where there is some (MTU overhead and the like)
  - a "Common mistakes" table (symptom, cause) where students are likely to go wrong
- `## Final configuration`: the complete `set` configuration for each node. It must be possible to
  push it as is to get a lab that passes the grader.
- Values the lab leaves open (labels, MACs, ESIs) are examples: say so.

## grade.py

- Runs on the netlab host:
  `python3 grade.py --id <multilab id> [--task N ...] [-v]`.
  Containers are `clab-ml-<id>-<node>`, reached over SSH with sshpass.
- Uses only operational commands (`show`, `ping`). It never changes configuration.
- Has one check for each gradable requirement in the readme, grouped by task, printing
  `[PASS]`/`[FAIL]`, and ends with a per-task summary. It exits non-zero if any check fails.
- Never depends on values that change between runs: MAC addresses, MPLS labels, timers, ESIs and
  system IDs. Read them from both ends and compare them (for example, the incoming label on one PE
  equals the outgoing label on the other).
- Reads configuration with `| display set`, and treats a statement as absent when a `deactivate` line
  covers it.
- Pings use `rapid`, retry once, and fail on `DUP!`. Loopback tests use `source <own loopback>`.
- Prefetches show commands in parallel for speed.
- Document in the docstring and in the readme what isn't graded.
- The `Lab`, `active()` and `Grader` helpers in `_template/grade.py` are shared code: copy them, don't
  reinvent them.

## Diagrams (draw.io)

- Routers use the `img/lib/ibm/vpc/Router.svg` icon. The core sits in a rounded blue container whose
  caption gives the AS, IGP and LDP/RSVP. Each customer site is in a dashed yellow box listing the CE
  loopback and unit addresses.
- Every link label (`edgeLabel` and edges) uses `labelBackgroundColor=none`.
- There is a legend box at the top right (address pools, VLANs, ID conventions) plus line samples for
  the core link, the attachment circuit and the service (pseudowire, EVPN and so on).
- Show every node, interface, address and loopback in `topology.yml`, and nothing that was removed.
- Export with `drawio -x -f png -s 2 -o NN-name.png NN-name.drawio`, then check the PNG visually.

## Workflow

- Work on a feature branch and open a PR against `main`. Never push to `main`.
- Get lab files onto the netlab host with git (push the branch, then pull or use a worktree there),
  not scp.
- Use `~/netlab/junoslab` on the netlab host by default: switch it to the branch and run the lab from
  there. Before switching, check `netlab status --all`: the branch must not change the folders of labs
  running from this checkout, because netlab runs each lab from its folder and `netlab down` must run
  in the directory the lab was started from. Only when that isn't possible, create a worktree
  (`git worktree add ~/netlab/junoslab-<topic> <branch>`). Remove it with `git worktree remove` once
  its labs are down and the branch is merged.
- Run netlab from the venv: `/opt/venvs/networklab_26.9/bin/netlab`. Start labs with
  `netlab up --plugin multilab -s defaults.multilab.id=<n>`, and check `netlab status --all` before
  picking an ID.
- Validation recipe, on a scratch lab only:
  1. Grade a fresh lab (expect failures).
  2. Push the answer's final configuration with `netlab config <template.j2>`.
  3. Grade again (expect a full pass).
  4. Run `netlab down --cleanup`.
- On devices, use `configure private`, never a shared `configure` with `rollback`. Don't change other
  people's running labs.
- The device credentials are in `scripts/get_junos_config.sh`.
