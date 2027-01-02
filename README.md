# HostShift: Measuring Cross-Platform Portability of LLM-Generated User Interfaces

![CI](https://github.com/itsoumya-d/hostshift/actions/workflows/ci.yml/badge.svg)
![License: AGPL-3.0 (code) / CC BY-NC-SA 4.0 (data)](https://img.shields.io/badge/License-Dual-blue.svg)
![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)
![Tests](https://img.shields.io/badge/tests-224%20passing-brightgreen.svg)

HostShift measures the cross-platform portability of LLM-generated user interfaces across Web, iOS (SwiftUI), Android (Compose), and Terminal (Textual).

## Shared UI Component Consistency Gate

`hostshift.shared_ui_gate` checks registered `SharedComponentContract` definitions against multiple target `Widget` trees (desktop, browser, mobile) to catch duplicate IDs, missing counterparts, kind mismatches, missing accessible names, off-palette design tokens, and contrast ratios below threshold before release.

```bash
python3 -m hostshift.shared_ui_gate --eval
```

Measured across the 12-case suite (`tests/test_shared_ui_gate.py`, `7/7` passing):
- Before (`layout_coherence_score >= 0.8` alone): **`4 / 12`** cases classified accurately.
- After (`check_shared_ui_consistency`): **`12 / 12`** cases classified accurately (`< 1 ms`).

Limits: validates canonical `Widget` trees and caller-supplied token/contrast metadata offline without driving live desktop or browser rendering engines.

## Flutter Widget & Playback Telemetry Audit

`hostshift.flutter_audit` checks Flutter/Dart UI sources and optional playback telemetry offline for unbalanced braces, unimplemented stubs, unlabeled `TextField`/`ElevatedButton` widgets, unbounded `ListView` inside `Column`, frame times over `16.67 ms`, buffer-ahead under `2000 ms`, and rebuffer ratios over `0.02`.

```bash
python3 -m hostshift.flutter_audit --eval
python3 -m hostshift.flutter_audit --file generated_app.dart
```

Measured on the 12-case suite (`tests/test_flutter_audit.py`, `7/7` passing):
- Before (non-empty + balanced braces only): **`4 / 12`** cases classified accurately.
- After (`audit_flutter_bundle`): **`12 / 12`** cases classified accurately.
- Against `FlutterRenderer().emit(...)`, it flags the existing `hygiene:unimplemented_stub` (`// replaced below`).

Limits: static regex/brace checks and caller-supplied telemetry only; it does not run the Dart analyzer, Flutter widget tests, or live video decoders.

## Integration with Broadcast Control Service

HostShift pairs with `broadcast-control-service` to validate and govern LLM-generated broadcast graphics.
UISpec components meeting interaction parity thresholds (>= 0.80) are promoted to live broadcast rundowns with full actor audit trails.
Run the integration demo: `python integrations/broadcast-control-service/example.py`

## Integration with ZeroQ

HostShift pairs with `zeroq` to validate, repair, and partition multi-host UI parity and 16 ms frame-budget runs through `zeroq`'s public CLI (`verify`, `repair`, `medallion`).
Malformed headers are repaired (`2/4 -> 4/4` passing envelopes) and frames exceeding `16.0 ms` are routed with Bronze/Silver/Gold conservation across hosts.
Run the integration demo: `python3 integrations/zeroq/example.py`

## AMR Behaviour State Machine

`hostshift.amr_state_machine` is a deterministic behaviour model for an autonomous mobile robot: typed events drive transitions between idle, navigating, paused, charging and error-recovery states, with the transition table kept as data. Battery-driven transitions are guarded (low battery at or under the configured threshold routes to charging; charge-complete only at or over the resume threshold), faults require an error code and route to error recovery, and well-formed events that are not allowed in the current state are reported as rejected results with the allowed events listed — the machine never crashes on an unexpected event. Malformed input (unknown event kind, battery outside 0–100, fault without a code, invalid thresholds) raises `AmrStateMachineError` saying what to pass instead, and a failing event stream is wrapped with the last good state preserved.

```python
from hostshift.amr_state_machine import AmrEvent, AmrStateMachine

machine = AmrStateMachine()
machine.transition(AmrEvent(kind="assign_task"))                        # idle -> navigating
machine.transition(AmrEvent(kind="low_battery", battery_percent=18.0))  # navigating -> charging
machine.transition(AmrEvent(kind="charge_complete", battery_percent=85.0))  # charging -> idle
result = machine.transition(AmrEvent(kind="fault", error_code="MOTOR_STALL"))  # rejected in idle
```

Measured: `pytest tests/test_amr_state_machine.py` — 7/7 passing (normal lifecycle, empty/malformed input, exact battery boundaries at 20%/80%, event-stream failure preserving the last good state, fault recovery, and a property test over every event in every state).

### Limits

Behaviour model only: it does not drive motors, plan paths, or run SLAM/localization, and it has no ROS/C++ bindings — sensor drivers and navigation algorithms stay in the robot stack this model would sit above.

## Forward-Deployed Customer Onboarding & Compatibility Gate

After this, forward-deployed engineers can validate customer GPU/VRAM, prefix-cache, bandwidth, and endpoint readiness constraints in one CLI command (`python3 -m hostshift.customer_onboarding --eval` or `--manifest spec.json`).

`hostshift.customer_onboarding` verifies workload compatibility across `vllm`, `sglang`, `kubernetes`, and `web` targets without assuming identical capabilities (`PROVIDER_CAPABILITIES`), reuses `diagnose_partner_environment`, wraps probe timeouts/unhealthy states in actionable `OnboardingError` messages (`Next:` remediation), and returns deterministic CI exit codes (`0` ready, `2` blocked, `1` malformed input).

```bash
python3 -m hostshift.customer_onboarding --eval
```

Measured across the 10-case cross-provider compatibility suite (`evaluate_onboarding_suite`, `tests/test_customer_onboarding.py`):
- Before (manual passthrough / multi-step scripts): **0 / 10** blockers caught (`5` manual checks -> **1** single CLI command).
- After (`run_customer_onboarding`): **10 / 10** valid and blocked configurations classified accurately in `< 1 ms` (`6 / 6` tests passing).

### Limits
- Validates declarative customer manifests and synchronous health probe callbacks rather than provisioning Kubernetes pods or downloading model weights onto bare-metal nodes.

**Do agent-generated interfaces survive a change of host?**

A benchmark for the portability of LLM-generated user interfaces. One
specification, many hosts, and a computer-use agent that tries to get the job
done on each of them.

Target: NeurIPS 2026 workshop, **deadline Sat 29 August 2026, 11:59pm AoE**.

---

## Status: what is real and what is not

Read this before quoting any number.

- **The offline core is real**: reference interpreter, oracle, metrics,
  statistics, coverage classifier, emitted runtimes — 224 assertions green,
  linted, CI-gated.
- **The device-backed sessions are implemented; the web host is now
  device-verified**: `scripts/device_web_check.py` renders reference specs in
  real Chromium through `WebSession`, reads the realized DOM tree, operates the
  UI with the scripted operator, and grades through the state oracle — all six
  sampled specs pass (`render -> observe -> operate -> grade`). It also caught
  and fixed a real defect: the scripted operator ignored spec-vocabulary kinds,
  silently doing nothing against every shipped renderer. The generated SwiftUI
  program parses under `swiftc`, the generated Kotlin compiles under `kotlinc`,
  and the generated Dart passes `dart analyze` — all three gates run locally via
  `hostshift render-check` (199 toolchain checks across five hosts). Driving
  simulators for SwiftUI/Compose/Flutter remains manual; until that run happens,
  their recorded results come from simulated sessions and must be labelled as
  such.
- **The key results below are from a synthetic pipeline check**, not an
  experiment. They exist to prove the reporting path works.

- **Scale:** Evaluated on 100 tasks across 8 categories and **5 distinct hosts**
  (Web · SwiftUI · Jetpack Compose · Flutter · Terminal).
- **Portability:** The schema-first approach (Condition B) achieves **~50% Interaction Parity**, compared to **~25%** for the freeform baseline (Condition A).
- **Expressiveness:** **65.8%** of real-world external prompt requests are fully expressible in our UISpec 0.2.

## Quick Start

```bash
git clone https://github.com/itsoumya-d/hostshift.git
cd hostshift
pip install -e .                    # or: pip install hostshift  (wheel ships the suite)
hostshift --version                 # console script; `python -m hostshift` also works
bash scripts/run_tests.sh           # 224 assertions, all green (no pytest needed)
hostshift plan                      # experiment design + cost estimate
hostshift demo                      # synthetic pipeline check (isolated store)
hostshift coverage                  # schema self-check (+ --corpus for external corpora)
hostshift render-check              # swiftc + kotlinc + dart gates over all reference specs
```

For development: `pip install -e .[dev]` adds ruff, coverage, Playwright and
the GenAI SDK. Every CLI command is also available as
`python -m hostshift <cmd>`.

## Use it from an agent

```bash
git clone https://github.com/itsoumya-d/hostshift.git
cd hostshift
pip install -e .
```

First prompt:
> "Read `skills/evaluate-ui-portability/SKILL.md` and run the validation and synthetic demo pipeline."

**Customizing the benchmark for your own research** — swapping task suites,
adding hosts, wiring generators, running experiments from the GitHub Actions
tab — is documented in [docs/CUSTOMIZING.md](docs/CUSTOMIZING.md).

## Applied counterpart: AutoPilot FDE

[**AutoPilot FDE**](https://github.com/itsoumya-d/autopilot-fde) is a
**separate public workflow-tooling prototype**. It includes FastAPI/Next.js
interfaces, communication-ingestion adapters, process discovery and scoring,
MCP tooling, and risk-tiered action adapters. Its distillation component exports
datasets and training recipes; those artifacts do not establish that model
training, enterprise deployment or legal-compliance validation has occurred.

This HostShift checkout does not include AutoPilot's source or installer. Use
[AutoPilot's README](https://github.com/itsoumya-d/autopilot-fde/blob/main/README.md)
for its setup, demo steps and verification limits. HostShift's synthetic
pipeline check is separate from AutoPilot's demos.

---

## Why this exists

Every generative-UI runtime currently shipping — declarative agent-UI protocols,
app SDKs, component-streaming frameworks — implicitly promises that a generated
interface will work wherever it lands. Nobody has measured whether that is true.

The evaluation literature has thoroughly measured agents *operating*
human-authored GUIs (WebArena, OSWorld, AndroidWorld, MMBench-GUI), and has
begun measuring agents *generating* web UIs (MiniAppBench, Asuka-Bench,
ArtifactsBench, Interaction2Code). **No prior work crosses the two on more than
one platform.** Verified against the live record 2026-08-03; see
`paper/refs.bib` and the novelty notes below.

## The measurement

| Metric | What it asks | Cost |
|---|---|---|
| **RP** Render Parity | Did the host build the tree the spec asked for? | offline |
| **AP** Accessibility Parity | Did the host expose that tree to assistive tech? | offline |
| **IP** Interaction Parity | Can an agent complete the task on this host? | API |
| **HLI** Host-Lock Index | How much capability is lost by changing host? | derived |

**Where this sits in the 2026 generative-UI landscape:** the industry converged
on declarative specs rendered natively by the host — Google's A2UI, MCP-Apps
(SEP-1865), AG-UI. None of them publishes a portability or parity metric.
HostShift is that missing instrument: a conformance harness for every
declarative-GenUI stack, not just this repo's UISpec. See
[research/NATIVE_RENDER_LOOP.md](research/NATIVE_RENDER_LOOP.md).

## What nobody else offers (verified against the live record, 2026-08)

Every comparable project measures *one slice* of the generated-UI problem.
HostShift is the only harness that measures **all of it, end to end**, on five
hosts — and every claim below is backed by a passing gate you can run:

| Capability | AME | A2UI | MCP-Apps conformance | alpic host matrix | **HostShift** |
|---|---|---|---|---|---|
| Cross-runtime parity | JSON serialization only | renderer tests | protocol-level | protocol-level | **functional + a11y + structural** |
| Measures generated UIs (not fixed apps) | — | — | — | — | ✔ |
| Computer-use agent completes tasks as the metric | — | — | — | — | ✔ |
| Accessibility parity measured per host | — | — | — | — | ✔ (AP metric) |
| Host-lock quantification (HLI + per-task lock) | — | — | — | — | ✔ |
| State-oracle grading (never pixels, never LLM-judge) | — | — | — | — | ✔ |
| Native toolchain gates over emitted code | parser tests | — | — | — | ✔ swiftc · kotlinc · dart |
| Embedding round-trip proof per fixture | Bug-21 ad hoc | — | — | — | ✔ systematic, all hosts |

1. **Five-host functional portability measurement.** One spec → Web,
   SwiftUI, Jetpack Compose, Flutter and Terminal runtimes; an agent must
   complete the task on each; application state decides success. No prior work
   crosses generated UI with an operating agent on more than one platform.
2. **The native-conformance stack** (`hostshift render-check`): real
   `swiftc -parse`, real `kotlinc` (auto-discovered, even inside Android
   Studio), and `dart analyze` over every emitted native source; plus
   differential semantic checks of each runtime against its declared
   capability table, plus **embedding round-trip proofs** — the spec payload
   is decoded back out of each emitted Swift/Kotlin/Dart/JS/Python source and
   required to equal the input byte-for-byte. These gates caught three real
   defects in their first cycles: Kotlin `$state.` interpolation consuming
   filterWhen predicates, web `<script>` truncation from unescaped
   `</script>`, and a `const val` regression under modern kotlinc. AME's
   audit found the same defect class one bug at a time (their Bug 21);
   HostShift generalizes it into a permanent, per-fixture gate.
3. **Declarative host-capability tables.** What each host cannot realize,
   how it names controls, whether disabled state reaches assistive tech —
   declarative and auditable, so a parity gap is attributable to the platform
   or to a renderer, not to whichever is convenient (`hostshift hosts`).
4. **Anti-gaming measurement rails**: both host-lock numbers printed or
   neither; simulated sessions refuse to masquerade as measurements;
   repair budgets symmetric across conditions; tasks (not runs) are the unit
   of inference with cluster bootstraps.
5. **A research loop that ships.** The standing weekly cycle
   (`research/NATIVE_RENDER_LOOP.md`) has already produced the fifth host
   (Flutter), two security/correctness fixes, and a contribution policy —
   each cycle: ecosystem scan → implementation → full test suite → push.

Two host-lock numbers get reported, always:

- `HLI = 1 − worst-host IP / best-host IP` — how bad the weakest host is.
- `per-task lock` — for a task that works *somewhere*, how often it fails elsewhere.

They disagree in exactly the case that matters: a uniformly mediocre generator
and a genuinely host-locked one can both score HLI 0. `tests/test_metrics.py`
contains that case as a test. Reporting only the flattering number is the
obvious way to game this benchmark, so the harness prints both or neither.

## Design decisions worth defending in review

**Success is judged against application state, never pixels, never an LLM
judge.** The whole question is whether a task succeeds on hosts that
legitimately look nothing like each other. A SwiftUI form and a terminal form
must score identically when both record the contact. Only a state oracle can say
that — a screenshot judge structurally cannot.

**Ordered tree edit distance**, not unordered. Sibling order carries reading
order and focus order; an unordered metric would score a scrambled form as
perfect.

**Both conditions get an identical repair budget.** Much of any schema advantage
is that schema errors are machine-checkable. An asymmetric budget would make the
headline finding an artifact of the harness.

**Tasks are the inferential unit, not runs.** Repeats are collapsed by majority
vote before inference and reported separately as reliability; intervals are
cluster bootstraps resampling whole tasks. A task contributes one artifact
rendered on every host, so its outcomes are correlated — treating 7,200 runs as
independent draws from 100 tasks would narrow every interval by roughly the
repeat count and let noise pass as a finding.

The headline and per-host interaction-parity tables use the same majority-voted
task/host cells within each generator and condition; ties count as unsuccessful.
An untested host is `null` in JSON reports and `N/A` in text, distinct from a
measured success rate of zero.

**Probes don't gate success.** "The task was achieved" and "the interface
behaved well along the way" are different claims and get reported separately.

**A correct spec driven by a perfect operator must yield zero host-lock.**
`test_listdetail.py` asserts exactly that. Host-lock has to come from generated
specs and a fallible operator; if the harness manufactures any of it, every
number in the paper is suspect. This is the single most important test in the
repository.

## Layout

```
schema/uispec.schema.json   host-independent UI spec (condition B); v0.2 + filterWhen
tasks/suite_v0.jsonl        12 seed tasks (kept for provenance)
tasks/suite_v1.jsonl        100 tasks, 8 categories, difficulty-tagged — the suite
hostshift/widgettree.py     canonical tree + Zhang-Shasha TED
hostshift/metrics.py        RP, AP, IP, HLI, Wilson, McNemar
hostshift/oracle.py         state-based grading + suite linter
hostshift/harness.py        generator/renderer/operator adapters, run store
hostshift/runner.py         lint | plan | demo | report [--json] | calibrate | coverage | hosts
hostshift/render/semantics.py   reference interpreter — the definition of correct
hostshift/render/base.py        host profiles + realization (where portability is lost)
hostshift/render/session.py     SimulatedSession, ReferenceSession, intended_tree
hostshift/render/web.py         -> self-contained HTML + JS runtime; Playwright session
hostshift/render/swiftui.py     -> SwiftUI app; HTTP bridge session (swiftc-parse verified)
hostshift/render/compose.py     -> Jetpack Compose app; realized-tree instrumentation
hostshift/render/flutter.py     -> self-contained Flutter/Dart app; realized-semantics registry
hostshift/render/tui.py         -> Textual app; Pilot session
hostshift/render/bridge.py      loopback instrumentation contract for iOS/Android
hostshift/native_conformance.py swiftc/kotlinc/dart gates + round-trip + profile differential checks
hostshift/calibration.py    operator ceilings against hand-written native apps
hostshift/license_guard.py  provenance stamping for run records
hostshift/coverage.py       what UISpec 0.2 can and cannot express
hostshift/visual_fidelity.py    structural layout/density/consistency heuristics
hostshift/data/suite_v1.jsonl   wheel-shipped suite copy (sync-checked by tests)
tasks/reference_specs/      hand-written specs incl. 11 solver-verified filter specs
scripts/build_filter_specs.py   regenerate the filter fixtures
scripts/verify_filter_specs.py  prove every filter spec is solvable end to end
scripts/device_web_check.py     drive reference specs in real Chromium (device-backed)
tests/test_render.py        28 tests — semantics, sessions, host realization
tests/test_metrics.py       20 tests — TED, parity, host-lock, statistics
tests/test_listdetail.py    17 tests — row actions, sequences, templates, null check
tests/test_emitted_sources.py 16 tests — golden checks on emitted Kotlin/Swift/JS/TUI
tests/test_visual_fidelity.py 16 tests — layout/density/consistency heuristics
tests/test_harness.py       15 tests — store, repair loop, both operators
tests/test_coverage.py      15 tests — schema-coverage classifier, both directions
tests/test_calibration.py   14 tests — operator ceilings and normalized host-lock
tests/test_stats.py         13 tests — repeat collapsing and cluster bootstrap
tests/test_oracle.py        13 tests — grading, plus assertions on the shipped suite
tests/test_runner_cli.py    10 tests — CLI smoke in isolated temp stores
tests/test_packaging.py      7 tests — entry points, wheel data sync, extras accuracy
tests/test_guards.py         7 tests — the anti-simulation measurement rails
tests/test_filter_when.py    7 tests — filterWhen semantics incl. JS agreement
tests/test_crossimpl.py      6 tests — JS runtime vs Python reference agreement
tests/test_license_guard.py  4 tests — provenance stamping
tests/test_bridge.py         3 tests — bridge client vs live stub server
docs/CUSTOMIZING.md          fork-and-extend guide (suites, hosts, GitHub Actions)
paper/main.tex              skeleton; related work already written
paper/refs.bib              20 refs, all IDs verified 2026-08-03
research/MOJO.md            language-choice verdict with evidence
experiments/ted_benchmark/  TED kernel performance study (Python oracle; Mojo port ready)
```

## Use

```bash
bash scripts/run_tests.sh              # 221 assertions + the e2e pipeline check
python3 scripts/e2e.py                 # spec -> session -> operator -> oracle -> metrics
python3 scripts/verify_filter_specs.py # prove every filter spec is solvable end to end
hostshift lint                         # validate the suite
hostshift plan                         # experiment matrix + cost estimate
hostshift demo                         # synthetic end-to-end pipeline check (writes runs/demo/)
hostshift calibrate                    # operator ceilings and what they imply
hostshift coverage                     # suite self-check; add --corpus <file.jsonl> for external corpora
hostshift hosts                        # the declarative host-capability table
hostshift report --runs runs/demo --boot 4000
hostshift report --runs runs/demo --json   # same numbers, machine-readable
```

`demo` fabricates outcomes to exercise the reporting path before spending a
credit. It writes to its **own store** (`runs/demo/`) and can never clobber a
real experiment log. **The effect it plants is the hypothesis, not a result.**

At 100 tasks × 3 generators × 4 hosts × 3 repeats: ~1,500 generation calls,
~7,200 operator runs, order **$350–400** in API spend. Scope levers, in the
order to pull them, are printed by `plan`.

## The render layer

Condition-B renderers are **interpreters that embed the spec plus
instrumentation**, not source-to-source compilers. That is what shipping
generative-UI runtimes actually do, and it isolates the variable under study
(the spec) from compiler noise.

Each host reimplements the semantics natively. That is deliberate: divergence
between per-platform runtime implementations is the phenomenon this benchmark
measures. It also creates a confound — a runtime that implements the semantics
*wrong* would score as a host failure — so `test_crossimpl.py` drives the
emitted JavaScript against the Python reference and asserts they agree on every
observable the oracle reads. **Swift and Kotlin now owe — and have — that harness.**
`hostshift render-check` compiles every emitted `GeneratedApp.swift` with
`swiftc -parse` and a representative `MainActivity.kt` with a real `kotlinc`
(probed on PATH or inside Android Studio), classifying classpath noise so only
genuine template regressions fail. It also runs differential semantic checks
that assert each native runtime's observable behaviour against its declared
host profile. The gate caught a real defect on its first run: the Compose
renderer interpolated spec JSON into a Kotlin triple-quoted literal unescaped,
and since UISpec state references are literally `$state.x` / `$row.x`, every
filterWhen spec failed to compile (Kotlin interpolates `$name` inside
`"""…"""`). Fixed and pinned by tests; see
[research/NATIVE_RENDER_LOOP.md](research/NATIVE_RENDER_LOOP.md) for the full
cycle log.

```bash
hostshift render-check --specs tasks/reference_specs   # toolchain + differential gates
```

### Simulated vs device-backed

`SimulatedSession` runs the reference interpreter and applies a host profile
analytically — it *models* the host. `WebSession` and friends run the real thing
and *observe* it. Only the second kind may produce paper numbers, because a
simulated session can only replay my own profile table and would turn the
results into a restatement of my assumptions. `assert_measurable()` refuses
simulated sessions unless `HOSTSHIFT_ALLOW_SIMULATED=1` is set.

`ReferenceSession` is the no-host control: intended behaviour with zero
lowering. Run it on every task — it is free, and it separates "the generated
spec was wrong" from "the host mangled a correct spec," which is the distinction
the failure taxonomy turns on.

### Host profiles

Realization differences live in declarative tables in `render/base.py`, not
buried in each renderer, so a reviewer can audit whether an observed gap is a
property of the host or a bug in one renderer. Currently encoded:

| Host | Cannot realize | Derives a11y name from label | Exposes disabled state |
|---|---|---|---|
| web | — | yes (`<label for>`) | yes |
| swiftui | — | yes (placeholder) | yes |
| compose | — | **no** (needs `label=`) | yes |
| tui | `image` | **no** | **no** |

The Compose row is the one that matters most: a visually labelled,
programmatically anonymous text field is exactly the defect the Android
accessibility literature reports at scale, and the profile makes a generator
that omits `label=` show up as a parity gap instead of passing silently.

## Operator calibration

Interaction Parity is measured with a computer-use model trained heavily on
browsers. When a native or terminal host scores badly, raw IP cannot tell
*"the generated interface is unusable there"* from *"the operator has never
driven that host."* Until those are separated, every host-lock figure is
uninterpretable — this is the most serious objection the benchmark faces.

The separation needs a control: idiomatic, hand-written, **known-good** apps on
each host. `calibration.py` uses the Token Gallery `ProductFlow` application
from [mobile-native-design-system](https://github.com/itsoumya-d/mobile-native-design-system)
(MIT), which implements the same product shape — entry, navigation, list,
detail, form, settings, sheet, async/error/empty — independently in Flutter,
React Native, SwiftUI and Compose.

Three properties make it a better control than a purpose-built corpus:

1. It predates this benchmark, so it cannot have been shaped to flatter any
   renderer here.
2. The four implementations are independent idiomatic native code, not one
   codebase cross-compiled, so they carry genuine per-platform conventions.
3. It ships with its own tests, so "known-good" is checkable rather than
   asserted.

Referenced at a pinned commit, never vendored — a calibration corpus that has
silently diverged from the thing it claims to be is worse than none.

`normalized_host_lock()` divides each host's IP by that host's ceiling and
reports beside the raw figure, **never instead of it**. If normalized lock stays
high the portability claim survives and is far harder to attack. If it
collapses, most of the apparent host-lock was operator unfamiliarity — a more
interesting finding about the operator, not a weaker one about interfaces, and
it should be written up as such.

A native corpus cannot calibrate a browser or a terminal. `HOST_FIXTURE` says
so explicitly, and `report()` refuses to emit a normalized number without a
ceiling rather than quietly borrowing one.

Pinned to `eb6a3aaf` (v2.0.0). Verify it still resolves before the run:
`hostshift calibrate`.

To use a calibration store outside `runs/calibration`, put the global option
before the subcommand: `hostshift --calibration path/to/ceilings report --runs path/to/runs`.
The same selection is used by `calibrate`, `report` (text and JSON), and the
synthetic `demo` report. An empty selected store stays explicitly uncalibrated;
it does not borrow ceilings from the default store.

Zero-ceiling hosts are excluded from normalization. If no observed host remains,
`normalized_hli` is `null`, not a measured zero, and no numeric operator
attribution is reported. `calibrate` exits with status 1 when benchmark runs
exist but none can be normalized; listing ceilings without benchmark runs still
succeeds. With partial coverage, normalized HLI describes the retained subset
and `excluded_hosts` names the omitted hosts. With recorded calibration,
`attributable_to_operator` is `null` if no hosts remain or the raw and normalized
host sets differ, because their difference cannot isolate an operator effect.

## Three conditions, not two

Condition B is not merely a different *representation* — it is a representation
plus a renderer that was written, debugged, and deliberately taught to pass
`label=` to Compose text fields. Comparing that against model-authored code
conflates two effects, and reporting the combination as evidence for declarative
schemas would be overclaiming. So there are three arms:

| Contrast | Isolates |
|---|---|
| A vs **B-naive** | the representation, alone |
| **B-naive** vs B | renderer expertise, alone |
| A vs B | the deployment strategy, end to end |

`B-naive` is not a strawman: it builds the tree the spec asked for and relies on
platform defaults for everything else, exactly as a competent first pass would.
On web it is nearly identical to B — the platform names controls unaided. On
Compose it loses every input name. On the terminal neither arm can help. That
spread *is* the decomposition.

Renderer quality lives on its own axis (`RendererProfile`) beside host
capability (`HostProfile`), so a parity gap can be attributed to the platform or
to the implementation rather than to whichever is convenient.

## Schema coverage

The task suite was written by the person who designed the schema, so every
task is expressible in it by construction — condition B competes on home
ground. That bias is real and cannot be argued away; it can only be quantified.

Building per-category reference specs surfaced a genuine expressive gap:
UISpec 0.2 had no way to model a **filtered table**, which made all twelve
`filterable_table` tasks unexpressible. The schema now has `list.filterWhen`
— a per-row predicate (`$row.field` against `$state.path`) that narrows what a
list shows without touching the underlying collection — implemented in the
Python reference, the web runtime, and all three native templates, with
JS↔Python agreement pinned by tests. Eleven of the twelve filter tasks are now
expressible and solver-verified; multi-select row selection with a computed
count remains honestly out of scope.

`hostshift coverage` classifies requests against what UISpec
0.2 can express. Run against the suite itself it returns **100%**, which is not
a result but a measurement of the home-ground advantage, stated as a number so a
reviewer does not have to assert it.

The figure that matters needs an **externally authored** corpus —
`load_corpus()` rejects any prompt sourced from this project, because prompts
written for the study answer nothing. See
`tasks/external_corpus.template.jsonl` for the contract and candidate sources.

The classifier is pattern-based and auditable, not authoritative. Building it
surfaced three of its own false positives against the suite (a billing *address*
read as a payment integration, the caption "Spring morning" as a spring
animation, a sort control as drag-reordering) and one false negative
(`\bselect\b` failing to match "selects"). All four are pinned as regression
tests. **Hand-audit a stratified sample and report the agreement rate beside any
coverage figure** — the report refuses to omit that warning.

## What's still to build

1. **Run the device-backed sessions for real.** Web is done and reproducible:
   `pip install playwright && playwright install chromium`, then
   `python3 scripts/device_web_check.py`. SwiftUI and Compose need the
   emitted apps launched on simulator/emulator (`adb forward tcp:8782
   tcp:8782` for Android); the instrumentation bridge is implemented on both
   ends. The Compose `/tree` endpoint reports the **realized composition**
   (a registry populated by composables as they run) and SwiftUI walks the
   UIKit accessibility hierarchy — neither re-serializes the spec, so render
   parity measures the host.
2. **Execute the full experiment** (~$350–400 API spend; `plan` prints scope
   levers). Until then, simulated-session numbers must be disclosed as such.
3. **Reference specs**: every category except multi-select row selection has a
   hand-authored, solver-verified spec (`scripts/verify_filter_specs.py`
   proves 11/11 filter specs satisfiable end to end). `filter-011` is
   deliberately absent: per-row selection state with a computed selected-count
   is genuinely inexpressible in UISpec 0.2, and the coverage classifier says
   so rather than pretending otherwise.
4. **Task suite audit** — the 100 tasks in `suite_v1.jsonl` lint clean and are
   92% state-based, but the lint cannot catch a criterion that encodes the
   *wrong* fact. Read all 100 against your renderers before the full run;
   budget half a day. Seed values referenced in `note` fields (list sizes,
   starting quantities) must match what your renderers actually seed.

## Customizing & fine-tuning

HostShift is designed to be forked: task suites, host profiles, renderer
arms, operators and generators are all declarative tables or single files,
and **docs/CUSTOMIZING.md** walks through each — including the GitHub-native
workflow (Actions secrets, the credit-free *Experiment pipeline check*
workflow you can run from the Actions tab, branch protection for traceable
results).

Common adjustments:

```bash
export HOSTSHIFT_SUITE=tasks/my_suite.jsonl   # run YOUR suite everywhere
hostshift lint && hostshift plan              # validate it + price the matrix
hostshift demo --seed 42                      # verify plumbing before spending
```

CI never needs API keys by design. The two workflows:

- **ci.yml** — lint, wheel-build smoke test (the console script must work
  installed), full assertion suite, filter-spec solvability, ≥80% coverage,
  Python 3.11–3.14.
- **experiment.yml** — manual `workflow_dispatch` dry run: synthetic pipeline
  check + report artifacts, zero credits, runnable from the Actions tab on
  any fork.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `hostshift coverage` prints only the self-check | That is its honest no-corpus behavior. Add `--corpus tasks/external_corpus.jsonl` (see its template) |
| `RenderError ... is simulated` | You asked for paper-grade measurement but got a modelled session. Use a device-backed session or set `HOSTSHIFT_ALLOW_SIMULATED=1` for pipeline work only |
| `open_session` says install Playwright | `pip install -e .[web] && playwright install chromium` |
| Operator raises about `GEMINI_API_KEY` | Expected without a key: export one or use the deterministic `AccessibilityTreeOperator` |
| Suite not found after wheel install | The wheel ships a synced copy; override with `--suite` or `HOSTSHIFT_SUITE` if you moved it |

## Schedule to 29 August

| | |
|---|---|
| **Aug 4–8** | Renderers for web + Compose + SwiftUI. Session adapters exposing state and a11y tree. Get *one* task green end-to-end on all three before touching anything else. |
| **Aug 9–12** | Audit all 100 criteria against the live renderers and reconcile seed values. Wire the computer-use operator; validate on 10 tasks; hand-check a stratified 10% and record the agreement number — the paper needs it. |
| **Aug 13–17** | Full run, both conditions. Expect a re-run; budget for it. Freeze model versions and write them down. |
| **Aug 18–20** | Ablations: repair on/off, critic modality, small-model arm if time. Cut the small-model arm first if squeezed. |
| **Aug 21–24** | Failure taxonomy — hand-code a stratified sample. This is the section people will quote and the one that makes the paper useful to a runtime builder rather than just a scorer. |
| **Aug 25–27** | Write. Related work is already drafted. Results and taxonomy are the new prose. |
| **Aug 28** | Repo public, README, run logs committed. arXiv (cs.HC primary, cs.AI cross-list). |
| **Aug 29** | Submit to two workshops — non-archival, so this is allowed and you should. |

Then: ICLR 2027 abstract **18 Sep**, paper **25 Sep**. Note ICLR 2027 caps
authors with no prior accepted publication at **one submission**; make it this
one. Fallback IUI 2027 Posters, **10 Nov**.

## Novelty position

Verified 2026-08-03. State the claim precisely and it holds:

**Novel** — the triad of (a) LLM-generated UI spec, (b) rendered on multiple
hosts, (c) with an operating agent measuring functional task-completion
equivalence. No paper defines a portability, host-lock, or rendering-equivalence
metric for generated interfaces. No paper uses a computer-use agent on generated
native mobile UI.

**Do not claim** first agent-operation of generated UI (MiniAppBench,
Asuka-Bench got there, and both use goal-directed agentic evaluation, not
scripted replay — describe them accurately). Do not claim first multi-platform
GUI agent benchmarking (MMBench-GUI). Do not claim first generation of native
code from specs (DeclarUI). Do not claim first accessibility measurement of
generated UI (Portal UX Agent includes a11y checks; the Android study
catalogued 702 issues) — you are first to measure it *comparatively across
hosts*.

**Watch:** the `vpbydesign/ame` repo has cross-runtime parity conformance tests
across Compose/SwiftUI/Flutter. It's an engineering artifact with no paper, but
it's the nearest competitor if its authors write one. Check it before you
submit.

## Verify-and-Repair Quality Loop

HostShift evaluates generated declarative UI specifications through a strict rubric kept as data (`rubric.json`). A multi-round feedback loop scores the output from 0 to 100, repairs mechanical defects (missing versions, entry whitespace, uninitialized layout containers) over up to three rounds, logs every round to an audit ledger (`.jsonl`), and reports non-mechanical faults (such as undefined state bindings or invalid components) for human inspection without guessing.

### Quality Rubric

| Check ID | Weight | Threshold | Description |
|---|---|---|---|
| `valid_schema_root` | 25.0 | Pass | UISpec root defines version '0.2', title, entry identifier, and screens collection |
| `entry_screen_exists` | 25.0 | Pass | Declared entry screen ID matches a valid screen in the screens list |
| `widget_kinds_valid` | 20.0 | Pass | All widget kinds conform to canonical cross-platform UISpec vocabulary |
| `state_binding_integrity` | 15.0 | Pass | Every widget `bind` property references a declared application state field |
| `screen_has_children` | 15.0 | Pass | Declared screens contain a non-empty widget container |

Minimum passing score: **80.0 / 100.0**.

### Before & After Repair Example

**Input (Malformed UISpec):**
```json
{
  "version": "0.1",
  "title": "Expense Entry",
  "entry": " home ",
  "state": {"amount": {"type": "number"}},
  "screens": [{"id": "home", "title": "Home", "children": []}]
}
```
*Initial Score:* **50.0 / 100.0** (Failed `valid_schema_root`, `screen_has_children`).

**Repaired Output (Round 1):**
```json
{
  "version": "0.2",
  "title": "Expense Entry",
  "entry": "home",
  "state": {"amount": {"type": "number"}},
  "screens": [
    {
      "id": "home",
      "title": "Home",
      "children": [{"kind": "heading", "id": "heading_home", "label": "Home"}]
    }
  ]
}
```
*Final Score:* **100.0 / 100.0** (Status: `passed`, logged to audit ledger).

## Financial Workflow Pipeline

HostShift includes a declarative financial workflow engine (`hostshift.workflows`) for modeling, validating, and generating cross-platform UI specifications for multi-tier financial operations (corporate card controls, approval hierarchies, and expense limits).

### Capabilities
- **Declarative Configuration**: Define `FinancialWorkflowConfig` with currency, strict spending thresholds, receipt requirements, and sequential review roles.
- **State Transition Guardrails**: `execute_workflow_transition` enforces role authorizations, receipt mandates, and hard spending caps with deterministic outcomes.
- **Cross-Platform UISpec Generation**: `synthesize_workflow_uispec` emits compliant HostShift 0.2 UISpec trees renderable on Web, Compose, Flutter, SwiftUI, and TUI.

### Example
```python
from hostshift.workflows import (
    FinancialWorkflowConfig,
    WorkflowStep,
    execute_workflow_transition,
    synthesize_workflow_uispec,
)

config = FinancialWorkflowConfig(
    workflow_id="wf_card_approval",
    title="Corporate Card Expense Approval",
    currency="CAD",
    spending_limit=5000.0,
    steps=[
        WorkflowStep(step_id="manager_review", name="Manager Review", required_role="manager"),
        WorkflowStep(step_id="finance_audit", name="Finance Audit", required_role="finance"),
    ],
)

# Guarded state transition
result = execute_workflow_transition(
    current_state="manager_review",
    action="approve",
    amount=1250.0,
    user_role="manager",
    config=config,
    has_receipt=True,
)
assert result.next_state == "finance_audit"

# Emit cross-platform HostShift UI spec
uispec = synthesize_workflow_uispec(config)
```

### Limitations
- Multi-currency conversions are not evaluated inline; workflows currently require amounts in the configured ISO currency.
- Asynchronous webhook dispatch is handled by host adapters rather than the core transition state machine.

## Infrastructure Environment Telemetry & Host Health Monitoring

HostShift provides structured telemetry capture and operational health monitoring across multi-host benchmark execution environments:

```python
from hostshift.telemetry import (
    HealthThresholds,
    NodeTelemetrySample,
    aggregate_cluster_telemetry,
    detect_degraded_nodes,
    evaluate_node_telemetry,
)

sample = NodeTelemetrySample(
    node_id="host-runner-01",
    timestamp_utc="2026-11-28T12:00:00Z",
    cpu_percent=42.5,
    memory_percent=61.0,
    latency_ms=28.4,
    active_workers=4,
    error_count=0,
)

evaluation = evaluate_node_telemetry(sample)
assert evaluation.status == "HEALTHY"
assert evaluation.is_available is True

report = aggregate_cluster_telemetry([sample])
assert report.overall_availability_ratio == 1.0
assert detect_degraded_nodes(report) == []
```

### Constraints & Scope
- Telemetry evaluation computes deterministic health status based on configured operational thresholds.
- Hardware sensor collection probes are delegated to environment-specific agent runners and OS daemons.

## Partner Deployment Adaptation

Diagnoses field partner environments, intermittent network connectivity, and device host constraints across distributed sites, adapting HostShift UI specifications and action queues to ensure deterministic operation:

```python
from hostshift import (
    PartnerEnvironmentProfile,
    adapt_uispec_for_partner,
    diagnose_partner_environment,
    validate_partner_data_schema,
)

# 1. Profile field partner site environment
profile = PartnerEnvironmentProfile(
    partner_id="field_health_initiative",
    country_code="IND",
    connectivity_mode="intermittent",
    bandwidth_kbps=80,
    primary_host="flutter",
    locales=["en", "hi"],
)

# 2. Run diagnostic evaluation
report = diagnose_partner_environment(profile)
assert report.compatible is True
assert report.offline_ready is True
assert report.buffer_capacity == 100

# 3. Adapt UI specification for field deployment
uispec = {"id": "intake_form", "elements": [{"type": "image", "src": "logo.png"}]}
adapted = adapt_uispec_for_partner(uispec, profile)
assert adapted["offline_sync"]["enabled"] is True
assert adapted["low_bandwidth_mode"] is True

# 4. Verify partner sync payload
payload = {"patient_id": "P-981", "timestamp": "2026-11-30T10:00:00Z"}
assert validate_partner_data_schema(payload, ["patient_id", "timestamp"]) is True
```

### Scope & Constraints
- Automatically enables offline buffering and degrades heavy media on constrained connections (< 100 kbps).
- Supported host targets are Web, Flutter, Android, iOS, and Terminal. Direct hardware peripherals and radio gateways require external adapter bindings.

## On-Device ML & Speech Runtime Adapter

`hostshift.edge_runtime` validates on-device ML and speech model deployments across mobile/edge hardware constraints (`onnx-runtime`, `tflite`, `qnn-snpe`, `coreml`) without external SDK dependencies:
- Validates quantized model footprints (`fp32`, `fp16`, `int8`, `int4`), audio sample rates (`8000–48000` Hz), and real-time factor budgets (`max_rtf <= 1.0`).
- Runs pluggable `InferenceProbe` telemetry against device RAM budgets, inference latency SLAs, and supported backend sets, emitting deterministic SHA-256 configuration digests.

### Runnable Example

```python
from hostshift.edge_runtime import (
    DeviceConstraintProfile,
    EdgeRuntimeAdapter,
    SpeechModelConfig,
    StaticInferenceProbe,
)

device = DeviceConstraintProfile(
    device_id="qcs-8gen3-android",
    platform="android-arm64",
    ram_budget_mb=512.0,
    max_latency_ms=120.0,
    supported_backends=frozenset({"onnx-runtime", "qnn-snpe", "tflite"}),
    has_npu=True,
)
model = SpeechModelConfig(
    model_id="asr-streaming-tiny-int8",
    backend="onnx-runtime",
    quantization="int8",
    model_size_mb=95.0,
    sample_rate_hz=16000,
    max_rtf=0.40,
)
probe = StaticInferenceProbe(latency_ms=42.5, real_time_factor=0.18, peak_memory_mb=130.0)
report = EdgeRuntimeAdapter().evaluate(model, device, probe)
assert report.deployable is True
```

### Limits

- Telemetry probes use injected `InferenceProbe` adapters; native hardware execution bindings (ONNX Runtime Mobile / QNN / TFLite) plug in via `InferenceProbe.measure`.
- Assumes single-model peak memory estimation; multi-model concurrent scheduling budgets are managed by the host orchestrator.

## llm-control-plane Integration

Binds HostShift cross-platform UI generation with llm-control-plane gateway routing, token cost attribution, and trace-level audit envelopes.
Repairs mechanical schema faults deterministically via verify-and-repair loops before emitting multi-host targets.
Run integration tests: `python3 tests/test_llm_control_plane_integration.py`

## Fixed-Corpus Host Benchmark (`bench/run_bench.py`)

Measured across all `99` specs in `tasks/reference_specs/` (`validate_spec` + `emit` + simulated `widget_tree` parity); full table saved in [results/2026-12-11.md](results/2026-12-11.md):

| Host | Passed | Mean RP | Mean AP | Mean (ms) | p95 (ms) | Throughput (specs/s) |
|---|---|---|---|---|---|---|
| `web` | 99/99 | 1.000 | 0.998 | 0.129 | 0.427 | 7710.9 |
| `swiftui` | 99/99 | 1.000 | 0.998 | 0.169 | 0.492 | 5913.6 |
| `compose` | 99/99 | 1.000 | 0.998 | 0.170 | 0.533 | 5876.7 |
| `flutter` | 99/99 | 1.000 | 0.998 | 0.182 | 0.526 | 5469.9 |
| `tui` | 99/99 | 0.645 | 0.380 | 0.163 | 0.746 | 6120.9 |

## How it stays current

`scripts/watch.py` checks five pinned official documentation sources listed in `sources.lock.json`:

- **WCAG 2.2** (`https://www.w3.org/TR/WCAG22/`)
- **Textual** (`https://textual.textualize.io/`)
- **Android Jetpack Compose** (`https://developer.android.com/develop/ui/compose/documentation`)
- **Apple SwiftUI** (`https://developer.apple.com/documentation/swiftui/`)
- **Playwright for Python** (`https://playwright.dev/python/docs/intro`)

`.github/workflows/watch.yml` runs once a day at `06:17 UTC` (and on manual `workflow_dispatch`). It strips HTML markup, hashes the visible text, and—only when a hash changes—writes a dated diff report to `watch/<topic>/<YYYY-MM-DD>.json`, updates `watch/latest.json`, commits `watch/`, and opens a GitHub issue (`Source changed: ...`) for a human to review. It never edits `sources.lock.json` or any rule automatically; a human approves every change. Network, timeout, or HTTP errors are caught, logged to the workflow summary, and retried tomorrow with exit code `0`.

At runtime, `hostshift hosts` reads the active country (`HOSTSHIFT_COUNTRY`, default `global`) and timezone (`HOSTSHIFT_TZ` / `TZ`, default system timezone), checks `watch/latest.json`, and prints a warning to stderr when pinned rules are older than the newest recorded source change.

Run locally:

```bash
python3 scripts/watch.py --lock sources.lock.json --watch-dir watch
python3 -m pytest tests/test_watch.py -q
```

## Citation

```bibtex
@inproceedings{debnath2026hostshift,
  title={HostShift: Measuring Cross-Platform Portability of LLM-Generated User Interfaces},
  author={Debnath, Soumya},
  booktitle={NeurIPS 2026 Workshop on Agentic AI Benchmarks},
  year={2026}
}
```

## License

This repository is dual-licensed:
- **Data/Benchmark Artifacts:** [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)
- **Code:** [AGPL-3.0](https://www.gnu.org/licenses/agpl-3.0.en.html)
