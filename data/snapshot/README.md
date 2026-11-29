# data/snapshot/ (not in git, except this README and MANIFEST.json)

## Use a snapshot someone already built
Use the **frozen `snapshot-v1`** release for all results (`snapshot-v1-draft` is superseded). The
zip holds the files at its top level, so it is extracted **into this folder**. Run the commands
from the repository root. GNU Make is not needed (`make snapshot-verify` is an optional alias for
step 3).

**1. Download** (or download `snapshot-v1.zip` from the release page in a browser):

```powershell
# Windows PowerShell
Invoke-WebRequest https://github.com/aaryapendharkar/G9---P4-ClickLess-AI----Conversational-Agent/releases/download/snapshot-v1/snapshot-v1.zip -OutFile snapshot-v1.zip
(Get-FileHash snapshot-v1.zip -Algorithm SHA256).Hash   # 45D705F111BE3EA284BF0DA95AA3E227CC2790A37B1FFD7502BCD446959EB871
```

```bash
# macOS / Linux
curl -fL -o snapshot-v1.zip https://github.com/aaryapendharkar/G9---P4-ClickLess-AI----Conversational-Agent/releases/download/snapshot-v1/snapshot-v1.zip
shasum -a 256 snapshot-v1.zip   # 45d705f111be3ea284bf0da95aa3e227cc2790a37b1ffd7502bcd446959eb871 (Linux: sha256sum)
```

**2. Extract into `data/snapshot/`.** The zip contains `MANIFEST.json`, which is also committed, so
the extraction must overwrite it (`-Force`, `-o`); the bytes are identical.

```powershell
Expand-Archive snapshot-v1.zip -DestinationPath data\snapshot -Force
```

```bash
unzip -o snapshot-v1.zip -d data/snapshot
```

`data/snapshot/MANIFEST.json`, `stations.json` and `routes/` must now exist directly in the folder
(not in a `snapshot-v1/` subfolder). Delete `snapshot-v1.zip` afterwards, or move it out of the
repository, so the working tree stays clean.

**3. Verify** (both shells):

```
python -m clickless.data.snapshot_report --verify-only
git status --short
```

The first must print `verify_manifest() -> [] (intact)`; anything else lists the files to download
again, and the app also refuses to load a mismatching snapshot. `git status --short` must print
nothing: the extracted data files are git-ignored and `MANIFEST.json` matches the committed one.
`.gitattributes` keeps that file's bytes (and so the snapshot id `snapshot:96dfbabb4837`) the
same on Windows checkouts.

## Build it (Aarya; needs internet)
1. Get a free API key at https://developer.nlr.gov/signup/ and put `NREL_API_KEY=...` in `.env`
   at the repo root (`.env` is git-ignored; never commit the key).
2. Trial run on a small area first: `python -m clickless.data.build_snapshot --states AZ`
   (`make snapshot-build ARGS="--states AZ"`).
3. Full US: `python -m clickless.data.build_snapshot` (`make snapshot-build`). AFDC is one
   request; OSM is fetched in batches of 100 stations (default: available public DC-fast
   stations) with pauses, so the full run takes a while.
   Every download is cached under `data/raw/` and `data/cache/`: if it stops, run it again and
   it resumes. `--refresh-afdc` forces a new AFDC download.
4. The build loads the result back through `DataStore`, runs the validator and only writes
   `MANIFEST.json` when nothing blocking is found. Commit only `MANIFEST.json`; share the
   `.json` files and `routes/` through the team drive.
5. A normal build is a **draft** (`"frozen": false` in the manifest). `snapshot-v1` was frozen
   from the reviewed draft without a rebuild by the **snapshot freeze** workflow
   (`python -m clickless.data.freeze_snapshot`, #170): same data files, manifest marked
   `"frozen": true` with `frozen_from`. A frozen snapshot is never changed; new data means a new
   snapshot version and an ADR.

## Use it in a run (how configurations select the snapshot)
Each config has `data.source: fixtures | snapshot` (`configs/config_{a,b,c}.yaml`; all three
default to `fixtures`). Two ways to switch:

- for one run, without editing any file, set `CLICKLESS_DATA_SOURCE=snapshot` in the shell:
  PowerShell `$env:CLICKLESS_DATA_SOURCE = "snapshot"`, Bash `export CLICKLESS_DATA_SOURCE=snapshot`,
  Command Prompt `set CLICKLESS_DATA_SOURCE=snapshot`. Then run `python -m clickless plan --config A "..."`.
  It applies to everything run from that shell, including the harness and `python -m evaluation.report`;
- for good, once the team agrees: set `data.source: snapshot` in the config files.

Before loading, `DataStore.from_config` checks that `MANIFEST.json` exists and that every file
still matches its hash; a missing, changed or partly copied snapshot is refused with the list
of files to fix. Tests always use the synthetic fixtures.

## Publish a draft snapshot for the team (issue #36)
1. Build: `python -m clickless.data.build_snapshot` (whole US) or add `--states AZ` (trial
   region). Do **not** use `--freeze` for a draft.
2. Report + zip: `python -m clickless.data.snapshot_report --pack results/snapshot-v1-draft.zip --out results/snapshot-report.md`
   (`results/` is git-ignored, so the zip can never be committed by accident).
   It re-checks the manifest, re-runs the validator and refuses to pack if anything blocks.
3. On GitHub: **Releases → Draft a new release**, tag `snapshot-v1-draft`, tick **Set as a
   pre-release**, attach `results/snapshot-v1-draft.zip`, publish.
4. Paste `results/snapshot-report.md` into issue #36 with the release link. It contains every item the
   issue asks for: retrieval windows, counts, warnings, `verify_manifest()` result, coverage of
   the benchmark requests and the `frozen` flag.
5. Do not commit the snapshot files (git-ignored). Teammates use the release + the verify step above.

## Routes / OSRM (routes/ starts empty)
`routing.mode: cache` (the default in configs A/B/C) only reads pre-made fixture routes, so it
cannot route real snapshot trips. To plan on the snapshot:

1. Set `OSRM_BASE_URL` in `.env`. `https://router.project-osrm.org` (in `.env.example`) is
   OSRM's public **demo** server: fine for a few trial trips, not for the full benchmark (it
   asks for light use). For the evaluation run, host OSRM yourself, e.g. with Docker and a
   Geofabrik extract:
   ```
   wget https://download.geofabrik.de/north-america/us/arizona-latest.osm.pbf
   docker run -t -v "$PWD:/data" ghcr.io/project-osrm/osrm-backend osrm-extract -p /opt/car.lua /data/arizona-latest.osm.pbf
   docker run -t -v "$PWD:/data" ghcr.io/project-osrm/osrm-backend osrm-partition /data/arizona-latest.osrm
   docker run -t -v "$PWD:/data" ghcr.io/project-osrm/osrm-backend osrm-customize /data/arizona-latest.osrm
   docker run -t -p 5000:5000 -v "$PWD:/data" ghcr.io/project-osrm/osrm-backend osrm-routed --algorithm mld /data/arizona-latest.osrm
   ```
   then `OSRM_BASE_URL=http://localhost:5000`. A whole-US extract needs far more memory; the
   benchmark routes cross many states, so pick extracts that cover them.
2. Copy `configs/config_a.yaml` to `results/config_a_snapshot.yaml` (git-ignored) and change
   `data.source: snapshot` and `routing.mode: osrm`.
3. Run `python -m clickless plan --config results/config_a_snapshot.yaml "..."`.

OSRM answers are cached in `data/cache/osrm/` (git-ignored) by the cache-first router, not in
`routes/`. Details: ADR 0010 (stations, places) and ADR 0011 (amenities).

## Add amenities to a stations-only snapshot (issue #36)
If OpenStreetMap is unreachable from your network, publish stations first
(`python -m clickless.data.build_snapshot --osm-scope none`, then a release such as `snapshot-v1-draft-stations`)
and add the amenities separately:

- **On GitHub's servers (no laptop needed):** Actions tab → **snapshot amenities** → **Run workflow**.
  It downloads the stations-only release, adds the amenities from Geofabrik's US extracts (see below)
  and publishes the result as the `snapshot-v1-draft` pre-release.
- **Locally (Overpass, small areas only):** unzip the stations-only release into `data/snapshot/`, then
  `python -m clickless.data.add_amenities --dir data/snapshot`, then `python -m clickless.data.snapshot_report --pack ...`.

Stations, vehicles and places are not changed; only `amenities.json` and `MANIFEST.json` are.

**Where the amenities come from.** The workflow reads Geofabrik's index for the exact download link of
every US state and territory extract (`python -m clickless.data.osm_extract regions`), splits them over
8 parallel jobs, keeps only the tags the Overpass query asks for (`osmium tags-filter`), exports them
(`osmium export`) and matches them to the target stations within 400 m (`osm_extract match`). The
publish job merges all matches through the same normalization as Overpass answers
(`add_amenities --from-raw`). Each extract's replication timestamp (the data date) is recorded in
`MANIFEST.json` under `sources.osm.extracts`. If one job fails, use "Re-run failed jobs".

## Add the route cache (issue #36)
Actions tab → **snapshot routes** → **Run workflow**. It downloads the published snapshot, builds every
benchmark origin → destination route with `scripts/build_route_cache.py` (public OSRM demo server,
1 request/s), checks the files and re-hashes `MANIFEST.json` (`python -m clickless.data.add_routes`),
and replaces the release's zip. Locally: unzip the snapshot into `data/snapshot/`, run the script, then
`python -m clickless.data.add_routes --dir data/snapshot`.

Order matters: **snapshot amenities** rebuilds `snapshot-v1-draft` from the stations-only release
without routes, so run **snapshot routes** again after it.
