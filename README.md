# ClickLess Charge

Provenance-aware conversational agent for EV charging planning — CSE 573 Semantic Web Mining,
Fall 2026, Group 9 (Deepti Ravi Kumar, Aarya Balkrishna Pendharkar, Manas Tole, Hriday Pradhan,
Ian Mello).

One natural-language request → a verified charging itinerary (connector-compatible, battery-
feasible under a documented energy model) → an explanation with sources and trade-offs → a
Google Maps handoff **only after the driver approves**.

```
PS> python -m clickless plan --config C "From Downtown Los Angeles to Santa Monica in my Model 3 Long Range, I have
    25% battery and want to arrive with at least 20%, and I'd like a coffee shop while I charge"
Stop at Los Angeles, CA - Industrial Street - Tesla Supercharger (NACS, 250 kW): charge 24% -> 28% in about 4 min (estimate).
  Source: AFDC, cached snapshot (source updated 2026-06-18)
  Nearby (requested): Daily Dose, Cafe Dulce Dos, Go Get Em Tiger
Arrive in Santa Monica with about 22% after ~33 min total (9 min of detour).
Why this ranks first (balanced priorities, in minutes-equivalent): driving 29 + charging 4 + detour penalty 5 + ...
Other options:
  Least detour: stop at 550 S. MAIN ST. - TOPAZ - Tesla Destination instead; about 11 min longer; ... loses coffee.
Open this route in Google Maps? (approval required)
```

## What the system does

1. **Understand the request:** origin, destination, vehicle, battery now and on arrival, connectors, power, detour
   limit, amenities and their priority, trade-off profile ("fastest", "no rush"). If a safety-critical value is
   missing, Config C asks for it instead of guessing.
2. **Retrieve** charging stations along the route from a versioned snapshot of AFDC stations and OSM amenities. Config C
   adds evidence from a knowledge graph.
3. **Plan and verify:** a deterministic planner builds itineraries that are connector-compatible and battery-feasible,
   and an independent verifier checks them.
4. **Rank and explain:** the recommended plan plus alternatives (fastest, best amenities, …), with every number
   traceable to the plan and every claim to its source.
5. **Hand off:** a Google Maps link, only after the driver approves an option.

## Configurations

All three share the same planner and verifier; they differ in understanding, retrieval and explanation
(`configs/config_{a,b,c}.yaml`).

| Config | Summary |
|---|---|
| **A**, classical baseline | rules extraction, category-gated TF-IDF matching with a documented positive-score credit floor, weighted ranking, template explanation; rejects incomplete requests |
| **B**, modern language stack | LLM extraction (Qwen3 8B, local via Ollama), Sentence-BERT matching, weighted ranking, template explanation |
| **C**, hybrid | B + KG evidence, clarification questions, source and freshness labels, evidence-grounded explanation |

`configs/config_c_nokg.yaml` (**C-noKG**) is the ablation without the KG. See [`evaluations/`](evaluations) for how
the configurations are compared.

## Status (Dec 8)

- **A, B and C run end-to-end** on the final frozen real-data snapshot v1.
- **The 150-item benchmark is frozen:** 50 dev / 100 test.
- **Held-out evaluation is complete:** all four configurations ran on the frozen 100-item TEST split with no failed
  configurations, errors or LLM fallbacks. The saved reports and analysis are in
  [`evaluations/final/`](evaluations/final).
- The independent planning oracle, route-distributed candidate retrieval and required accessible-restroom handling
  are implemented.
- **Headline TEST result:** B/C improved exact request match from 0.380 to 0.720 and oracle-feasible planning
  from 0.386 to 0.571 relative to A. B, C and C-noKG produced identical understanding and planning outcomes;
  Config C additionally provided complete KG source coverage for its displayed evidence.
- **Ranking relevance subset:** B/C achieved nDCG@3 0.956 versus A's 0.699 on the 17 scoreable items. The
  subset is small and its confidence intervals are wide; see [`evaluations/final/ndcg.md`](evaluations/final/ndcg.md).
- Config A uses weighted ranking in the frozen evaluation. Logistic-regression training remains optional
  post-evaluation work tracked in issue #79; it was not part of the reported A/B/C comparison.

There are currently no expected-failure (`xfail`) tests. Open follow-up work is tracked in GitHub issues rather
than encoded as expected test failures.

## Repository layout

| Course category | Where | What |
|---|---|---|
| **CODE** | [`src/`](src) | `src/clickless/`: the system (pipeline, NLU, retrieval + KG, planning, ranking, explanation, handoff). `src/evaluation/`: benchmark tooling, independent oracle, metrics, statistics, report |
| | [`scripts/`](scripts) | one-off build scripts (e.g. the route cache) |
| | [`configs/`](configs) | configuration A/B/C wiring and the energy, trade-off, relaxation and retrieval parameters |
| **DATA** | [`data/`](data) | synthetic test fixtures, curated vehicle table, the snapshot manifest. The snapshot itself is downloaded (see below) |
| | [`benchmark/`](benchmark) | the 150 annotated requests, the frozen 50 dev / 100 test split, double annotations |
| **EVALUATIONS** | [`evaluations/`](evaluations) | methodology (oracle, metrics, split, statistics), how to reproduce, and the reports we cite |
| other | [`tests/`](tests), [`docs/`](docs) | unit/integration tests; architecture, team plan, annotation guide, demo script, design decisions (`docs/decisions/`) |

Owners by module:

| Path | What | Owner |
|---|---|---|
| `src/clickless/contracts/` | shared Pydantic types + stage Protocols | everyone (2 approvals) |
| `src/clickless/data/`, `handoff/`, `data/` | AFDC/OSM/vehicle ingestion, provenance, snapshot; Maps URLs + approval gate | Aarya |
| `src/clickless/nlu/`, `explain/` | rules/spaCy/LLM extraction, clarification, priority phrases; explanations | Deepti |
| `src/clickless/retrieval/` | corridor retrieval, TF-IDF/SBERT matching, ontology + KG | Manas |
| `src/clickless/planning/`, `ranking/` | routing, energy, charging-time estimate, filters, planner, verifier, relaxation; cost + trade-offs | Hriday |
| `src/evaluation/`, `benchmark/`, `evaluations/` | benchmark schema/splits, independent oracle, metrics, statistics, harness, reports | Ian |
| `src/clickless/pipeline.py` | orchestration, config wiring | weekly integration captain |

## Setup

Run these commands from the repository root. Python 3.10 or newer is required.

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,nlp,kg]"
```

If PowerShell blocks activation, allow local scripts for only the current terminal and try again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

### macOS and Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev,nlp,kg]"
```

The `nlp` extra installs Sentence-BERT for Configs B/C; `kg` installs rdflib for Config C. After
activation, the same direct Python commands work in both shells:

| Task | Direct command |
|---|---|
| Run the test suite | `python -m pytest` |
| Run the fixture demo | `python -m clickless plan --config A --no-input "From Phoenix to Flagstaff in my Spark LR, I have 65% battery and want to arrive with at least 20%, lunch stop and a wheelchair accessible restroom please"` |
| Verify the downloaded snapshot | `python -m clickless.data.snapshot_report --verify-only` |
| Validate benchmark files | `python -c "from evaluation.schema import load_items; [print(split, len(load_items('benchmark/requests/' + split))) for split in ('raw', 'dev', 'test')]"` |

GNU Make is optional. Where it is installed, `make setup`, `make test`, `make demo`,
`make snapshot-verify` and `make bench-check` are aliases for the corresponding direct commands.
Windows contributors do not need to install Make.

CI runs the full non-network suite on Linux and a focused CLI, pipeline, benchmark and fixture-demo
smoke on Windows and macOS. Snapshot and local-model checks remain manual because those artifacts
are intentionally not stored in git.

**Snapshot (real data).** It isn't in git. Download `snapshot-v1.zip` from the repository's GitHub release
`snapshot-v1` (or the team drive) and unzip it into `data/snapshot/`, so that `data/snapshot/MANIFEST.json`,
`stations.json` and `routes/` exist. Then verify it:
```bash
python -m clickless.data.snapshot_report --verify-only   # = make snapshot-verify; must print: verify_manifest() -> [] (intact)
```
The app refuses to load a snapshot that doesn't match its manifest. Building a snapshot yourself is described in
`data/snapshot/README.md`.

**LLM (Configs B and C).** Run Ollama with `qwen3:8b` at the pinned digest (`docs/VOYAGER_LOCAL.md`). The app doesn't
read `.env` by itself; set the variables in the shell:
```powershell
$env:CLICKLESS_DATA_SOURCE = "snapshot"            # default is the synthetic fixtures
$env:VOYAGER_BASE_URL = "http://localhost:11434/v1"
Remove-Item Env:VOYAGER_API_KEY -ErrorAction SilentlyContinue  # local Ollama needs no key
# Bash: export CLICKLESS_DATA_SOURCE=snapshot VOYAGER_BASE_URL=http://localhost:11434/v1; unset VOYAGER_API_KEY
```

`VOYAGER_API_KEY` is a generic bearer-token variable despite its name: a hosted OpenAI-compatible
endpoint can use its own provider-issued key. A standard OpenAI API key is not a drop-in replacement
for the reproducible project setup because Configs B/C pin `qwen3:8b`; changing to a model offered by
another provider changes the evaluated configuration. Outside-ASU users can run the pinned model
locally through Ollama without any API key. See `docs/VOYAGER_LOCAL.md` for provider requirements.

## Running it

| | |
|---|---|
| `python -m clickless plan --config C "<request>"` | plan one request; asks clarification questions and asks before the Maps handoff |
| `python -m clickless plan --config A "<request>" --json` | the full `PlanResult` as JSON; `--no-input` never prompts |
| `make demo` | Config A on the synthetic fixture world (no snapshot or LLM needed) |
| `docs/DEMO_SCRIPT.md` | the six demo scenarios on the snapshot, with setup and warm-up |

Only trips whose route is in the snapshot's route cache can be planned.

## Evaluating it

```bash
python -m evaluation.report --configs A B C --split dev   # = make eval-dev; or make eval-dev CONFIGS="A B"
python -m evaluation.report --configs C-noKG --split dev  # KG ablation
python -m evaluation.report --from results/<timestamp>    # rebuild a report from saved runs
make bench-check                                          # validate every benchmark file
```
Evaluation needs the snapshot. A `--split` run (dev, test) on the synthetic fixture world is refused before anything
runs (#119): set `CLICKLESS_DATA_SOURCE=snapshot` first. For a quick smoke run on the fixtures, pass
`--items benchmark/requests/dev/fixture_smoke.jsonl` instead of a split.

Runs write `results/<timestamp>/report.md` + CSVs (git-ignored). The held-out test split needs `--final`. The
methodology and how to reproduce are in [`evaluations/README.md`](evaluations/README.md).

## Read next
1. `docs/ARCHITECTURE.md`: pipeline, config wiring, dependency rules
2. `docs/TEAM_PLAN.md`: ownership, learning swaps, captain rotation, timeline
3. `docs/TRADEOFFS.md`: response to the TA's trade-off feedback
4. `evaluations/README.md`: evaluation methodology
5. `CONTRIBUTING.md`: how to work without stepping on each other
6. `docs/VOYAGER_LOCAL.md`: local Qwen setup and model comparison
