---
name: analogflow-standard5-tabpfn
description: Predict Standard-RC five-PVT post-layout stability for NMCNR, SMCNR, Cascode or TCFC from complete sizing and real same-candidate schematic TT8 measurements, then return the frozen Strategy B DE fitness. Use when transferring or integrating this existing AnalogFlow surrogate capability, checking model assets, or replaying acceptance samples.
---

# AnalogFlow Standard-RC TabPFN

Provide post-layout **PM, GM, s_m and m_t** predictions and the Strategy B
fitness tuple for four existing circuit families. Use the receiving AnalogFlow
installation for candidate generation, real N1 measurements, Chain decisions
and physical verification.

## Start here

1. Read [integration.md](references/integration.md). Resolve this directory from
   the skill installation location; commands work from any working directory.
2. Use the recipient's authorized local checkpoint. Set
   `ANALOGFLOW_TABPFN_MODEL_PATH` or pass `--model-path`; see
   [licensing.md](references/licensing.md) for the original public terms reference.
   Keep license credentials on the recipient machine.
3. Choose the recorded runtime profile and run `scripts/standard5.py verify`
   once after extraction and path configuration. The command checks packaged
   assets and the external checkpoint. Use `verify --assets-only` for a CPU
   package check before configuring a weight. No manual hash entry is needed.
4. Run CPU score replay and the relevant GPU acceptance sample before connecting
   to a new AnalogFlow installation. Preserve the acceptance report externally.

## Integration order

- Apply the P1 width/grid projection **before** N1 using the receiving DE's
  original search box and grid. Preserve rejection slots and budgets.
- Export complete projected sizing, the sizing actually measured by N1 and
  the same job's full N1 judge report. Use `scripts/export_n1.py` to read those
  artifacts and validate correspondence; see `--help` for the required paths.
- Prepare a batch, predict five standard-RC PVTs, and score with the frozen
  per-circuit specification and directional error allowances.
- Return the tuple `[failing items, normalized deficit, -minimum relative margin]`
  to the receiving DE's existing parent/trial comparison. Preserve its tie policy.
- Pass selected **complete sizing** to the receiving physical Chain. Predictions
  are not DRC/LVS, PEX or post-layout signoff results.

Use `scripts/standard5.py --help` for commands and [method.md](references/method.md)
for feature order, calibration and scoring definitions. The receiving agent must
record proposals and execute physical stages through its actual `controller.chain`
integration, with unchanged production defaults until acceptance is complete.

## Scope and failure handling

- Supported circuits: `NMCNR`, `SMCNR`, `Cascode`, `TCFC` and their documented
  `amp_*` aliases. Other topologies or changed PDK/layout recipes need new evidence.
- Proxy axis: standard RC only, exactly five locked PVTs. There is no 25-RC
  inference capability or dataset in this package. N1's separate archived axis
  supplies nonstability scoring; it is explicitly listed per circuit in the manifest.
- Use the fixed `tabpfn-v3.5-20260909.safetensors` checkpoint with the supplied
  contexts. One shared pretrained weight is used by all circuits. This package
  contains no model file and never downloads or upgrades one. A different file
  fingerprint fails before loading; do not replace the locked version.
- Never replace failed N1, missing corners, nonfinite target predictions,
  mismatched candidate data or invalid replies with zeros, a nominal-only pass
  or an unrecorded fallback. The adapter raises an error. The receiving controller
  records invalid slots or aborts a failed evaluator batch using its existing policy.
- Do not infer universal benefit from this handoff. TCFC's archived A/B endpoints
  were unchanged and proxy-infeasible; no new endpoint physical signoff is bundled.

## Files

`assets/contexts/` contains four Standard5 contexts. The model stays at the user's
configured external path. `assets/contracts/`, `guards.json` and `p1_domains.json` define scoring
and width checks. `runtime/` contains portable inference and scoring.
`assets/fixtures/` contains archived generation-zero acceptance batches.
`SOURCE_PROVENANCE.json` records upstream origins; those repository paths are
historical references, not runtime dependencies. `SHA256SUMS` verifies delivery
files. It is a transfer/version check, not a prediction feature or an accuracy metric.
The recorded local relocation and four-circuit GPU checks are in
[acceptance.json](references/acceptance.json); repeat acceptance on the recipient machine.
Chinese workflow: [README](https://github.com/qlf2228622081-cmyk/qlf-RCpredict#readme)
and [usage guide](https://github.com/qlf2228622081-cmyk/qlf-RCpredict/blob/main/docs/USAGE_ZH.md).
The fixed Release supplies a separate licensed model archive. Model loading remains
local and fixed even when the optional archive is downloaded manually.
