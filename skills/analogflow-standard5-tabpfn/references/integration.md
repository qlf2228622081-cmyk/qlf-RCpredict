# Receiving-environment integration

## What must be transferred

Transfer the **whole** `analogflow-standard5-tabpfn/` directory. The essentials
are the per-circuit contexts, feature/target definitions, scoring
contracts, error allowances, runtime code, dependencies, instructions and license.
Keep the small archived samples to verify the move. `SHA256SUMS` is a convenient
file fingerprint list: it detects damage/version mismatches, not model quality.
It requires one verification command after extraction, not manual hash management.
The checkpoint is not in this package: configure your own local, authorized
`tabpfn-v3.5-20260909.safetensors` file. Its SHA256 is fixed in the manifest, so
different weights are rejected even if their filename or advertised version agrees.
The file may stay anywhere readable on the receiving machine, outside the skill.
There is no model download, API call adapter or model upgrade mechanism.

An environment tarball, old experiments, complete simulation logs, nonstandard-RC
labels, PDK files and user credentials are not included. `__pycache__` is unnecessary.

The directory is also the installable skill. For Codex, copy it into an existing
user-selected skills directory such as `~/.codex/skills/`; keep all assets inside
the directory. Restart/reload the receiving client as required by that client.
Python scripts also work without installing a skill. Installation on a different
machine and production integration have not been executed by this delivery.

## Environment and first checks

Use a dedicated Python environment with the fixed recorded profiles:

| Scope | Python | PyTorch | CUDA build | TabPFN |
|---|---|---|---|---|
| NMCNR, SMCNR, Cascode | 3.11.18 | 2.7.1+cu126 | 12.6 | 10.0.0 |
| TCFC | 3.12.13 | 2.10.0+cu128 | 12.8 | 10.0.0 |

`requirements-three-circuit.txt` and `requirements-tcfc.txt` record principal
dependency versions from those installed environments. They are not a complete
wheelhouse; dependency installation may require network access. Use the matching
PyTorch CUDA wheel source for the pinned build. Detailed original runtime records
are in `assets/runtime_profiles/`; their original absolute paths are metadata only.
CPU checks need NumPy and PyYAML. Actual inference requires CUDA and sufficient
free GPU memory; the archived offline runtime used about 1.6 GiB peak allocations,
which is an observation on one GPU, not a new hardware minimum guarantee.

Set the skill, Python and checkpoint paths on the **receiving** machine:

```bash
SKILL_DIR=/path/to/analogflow-standard5-tabpfn
PYTHON_BIN=/path/to/matching/environment/bin/python
export ANALOGFLOW_TABPFN_MODEL_PATH='/absolute/path/to/tabpfn-v3.5-20260909.safetensors'
"$PYTHON_BIN" "$SKILL_DIR/scripts/standard5.py" verify
"$PYTHON_BIN" "$SKILL_DIR/scripts/standard5.py" replay-scores
"$PYTHON_BIN" -m unittest discover -s "$SKILL_DIR/tests" -v
```

For one command, `verify --model-path /absolute/path/to/your/checkpoint.safetensors`
or `predict ... --model-path /absolute/path/to/your/checkpoint.safetensors` overrides
the environment variable. Paths are resolved locally; they are not stored in the
model identity. Missing/unreadable files and wrong fingerprints fail before Torch
loads the checkpoint. No replacement weight is selected automatically. Keep model,
TabPFN and the two recorded runtime profiles fixed; this handoff does not add upgrades.

Without a weight, `verify --assets-only`, `replay-scores` and the unit tests still
work on CPU. `verify --assets-only` explicitly reports that the checkpoint was not
checked. GPU acceptance and actual predictions require your configured local file.

Then run GPU acceptance with the matching profile; keep outputs outside the skill:

```bash
"$PYTHON_BIN" "$SKILL_DIR/scripts/acceptance.py" --gpu --circuit NMCNR --out /tmp/standard5-nmcnr-acceptance
```

Repeat for the circuits being integrated (TCFC in its recorded environment).
The script compares all predictions for eight archived candidates × five PVTs ×
four metrics per circuit. Prediction tolerance was fixed at absolute `1e-4` in
each metric's physical unit plus relative `1e-5`. GPU score floats use the same
tolerance, categorical failures and candidate ranking remain exact. CPU archived
score replay checks numbers with `atol=rtol=1e-10`. Investigate a failed comparison;
do not silently relax tolerances or edit expected results. A changed runtime
profile needs its own recorded numerical acceptance.

## N1 export and scoring

For a single completed job, run `scripts/export_n1.py --help`. It reads the
requested full sizing JSON/numeric vars file, the actual N1 job's vars file and
judge report, checks correspondence and writes the structure below. It requires
no checkpoint or GPU and never launches simulation. Numeric `.param` exports
accept decimal/scientific literals; expressions and SPICE suffixes must first be
resolved by the original N1 environment in the contract's units.

Use a real job export with this structure (see `fixture` for complete examples):

```text
{
  "circuit": "NMCNR",
  "generation": <nonnegative integer>,
  "candidates": [
    {
      "candidate_id": <unique job/slot ID>,
      "sizing": <complete projected parameter dictionary>,
      "n1_sizing": <parameters parsed from that N1 job's actual vars.spice>,
      "n1_report": <that same job's full judge_result.json>
    }
  ]
}
```

The above is a schema description, not runnable JSON. Do not populate `n1_sizing`
by copying the requested sizing without checking the N1 job artifact. Compare
all parameters including actual `I_Ib`/`Ib`. Integer `8` and float `8.0` compare
numerically equal in this receipt; no quantization or unit conversion is applied.
Sizing names and the N1 scoring PVT axis are frozen per circuit in the manifest.
Width/length units are µm, MOS multiplicities are counts, and `I_Ib` is A for the
supplied circuit interfaces. Use the actual feature order in the manifest rather
than dictionary insertion order. Preserve the original PDK and layout recipe.

The export must retain diagnostic nonfinite values losslessly. `api.read()` converts
raw JSON Infinity/NaN into explicit `__nonfinite_float__` markers; for direct Python
calls use `api.encode_nonfinite(report)` before exporting. Scoring restores these
diagnostics: an infinite settling time remains a specification failure. Nonfinite
TT8 inputs and surrogate outputs are always rejected.

Example command sequence using an **archived** sample, not a new experiment:

```bash
"$PYTHON_BIN" "$SKILL_DIR/scripts/standard5.py" fixture --circuit NMCNR --output /tmp/standard5-n1.json
"$PYTHON_BIN" "$SKILL_DIR/scripts/standard5.py" prepare --input /tmp/standard5-n1.json --output /tmp/standard5-request.json
"$PYTHON_BIN" "$SKILL_DIR/scripts/standard5.py" predict --request /tmp/standard5-request.json --response /tmp/standard5-response.json
"$PYTHON_BIN" "$SKILL_DIR/scripts/standard5.py" score --input /tmp/standard5-n1.json --request /tmp/standard5-request.json --response /tmp/standard5-response.json --output /tmp/standard5-scores.json
```

For live use replace `/tmp/standard5-n1.json` with the receiving N1 export.
Request/reply identities are computed internally; do not type hashes into jobs.
File checksum verification is an extraction/startup task. The inherited model
loader also verifies its checkpoint/context before loading. Small internal
request identities bind asynchronous responses to their input, without requiring
per-generation checksum inventories or a new experiment bookkeeping system.

## Connecting the receiving AnalogFlow pipeline

1. Use `chain.propose` to record this optional evaluator integration, its scope
   and expected effect. Run receiving Chain stages through their actual dependencies
   and quality gates. This skill does not replace `controller.chain` or start EDA.
2. Keep DE's seed, starting population, parameter bounds/grid and slot accounting
   explicit. Call `api.project_p1(circuit, sizing, search_box, steps)` before N1.
   A rejected slot remains a rejection. Do not redraw it for extra budget.
3. Execute genuine N1 on the returned complete sizing. Export both actual measured
   parameters and the report. `prepare` rejects incomplete/invalid TT8, nonpositive
   TT PM, failed exam/measurement validity, a changed N1 axis, width violations,
   or geometry overlap with the context. Geometry identity excludes Ib for this
   exclusion rule; full sizing identity still includes it for physical pairing.
4. Batch accepted N1 candidates for frozen TabPFN. `score` checks exact candidate
   IDs, sizing/report correspondence, five conditions and all four finite targets.
   It hands stability scoring to the proxy and retains other N1 items.
5. Return each tuple to the receiving DE's parent/trial comparison. Do not replace
   DE with simply selecting the best candidate of the generation. Use the same
   evaluator for incumbent parents and trials; never compare stale N1-only tuples
   with new Strategy B tuples. Preserve exact tie handling and evaluation budgets.
6. Record failures. This adapter raises exceptions rather than assigning an
   arbitrary fallback score. The receiving controller must map candidate-invalid
   cases to its documented invalid-slot policy and stop a failed evaluator batch;
   it must not turn missing predictions into passes or silently switch models.
7. Lock/export selected complete sizing and submit it to the receiving physical
   flow. Require DRC/LVS and valid same-layout PEX before Standard-RC five-PVT
   POST evaluation. Missing/invalid or spec-failing results are recorded as such.
   Extra RC studies are outside this delivery. Do not change a running/frozen
   production instance or claim physical signoff from a proxy fitness tuple.

If the receiving N1 measurement definitions, PDK, circuit equations, layout
recipe, features, corner axis or specs differ, stop the direct drop-in integration
and assess that change explicitly. Old contexts/allowances cannot establish
accuracy for that changed domain. Do not overwrite bundled frozen assets.
