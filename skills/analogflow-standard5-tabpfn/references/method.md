# Frozen prediction and DE feedback method

## Assets and scope

One user-provided local `tabpfn-v3.5-20260909.safetensors` checkpoint is used with
four circuit-specific context datasets. Each context contains 200 distinct
geometries × five Standard-RC PVTs = 1,000 rows; the delivery contains 4,000 rows.
No gradient fine-tuning or independent learned weight per circuit is implied.
`TabPFNRegressor.fit` constructs the in-context predictor using these examples.
Four scalar target predictors are fitted separately, each with four estimators,
random state 17 and float32 input/inference. The loader is locked to TabPFN 10.0.0,
CUDA, and disabled TF32. Normalization uses the supplied context only.
The checkpoint is external to this lightweight package, with the exact frozen
content fingerprint in the manifest. Its path is supplied by `--model-path` or
`ANALOGFLOW_TABPFN_MODEL_PATH`. No model download or upgrade is performed.

The output is **post-layout electrical stability**, not extracted R/C elements,
all circuit specifications, or an all-corner physical certificate.

## Inputs and outputs

Concatenate sizing in `manifest.circuits[circuit].sizing_names` order, same-design
true N1 TT8, the inherited five-position RC code `[1,0,0,0,0]`, and five-PVT onehot.
The unused RC positions are always zero; no nonstandard-RC labels are loaded.

| TT input | Unit | Transform |
|---|---|---|
| gain_db | dB | identity |
| gbw_hz | Hz | log10 |
| pm_min_deg | degree | identity |
| gm_db | dB | identity |
| power_mw | mW | log10 |
| psrn_db | backend negative-dB PSRR−, 0.1 Hz | identity |
| sr_v_per_us | V/µs | log10 |
| settling_s | s | log10 |

Use positive inputs for all log transforms. Outputs in order are `pm_min_deg`
(degree), `gm_db` (dB), `s_m` (dimensionless), `m_t` (dimensionless), in original
physical units without target logs. For context X,Y the runner computes means
and standard deviations (floored at `1e-12`), predicts standardized targets and
then reverses the target normalization.

Locked proxy PVT order:

1. `tt_1p80V_27C`
2. `fs_1p98V_125C`
3. `ss_1p62V_m25C`
4. `ff_1p98V_m25C`
5. `sf_1p62V_125C`

These proxy PVTs are separate from the N1 nonstability scoring axis; the latter
is recorded per circuit in `assets/manifest.json`, including the historical
Cascode six-corner schematic axis. There are no N1 RC-variant inputs here.

## Directional error allowances (offline calibration)

The historical calibration uses geometry-grouped five-fold out-of-fold residuals,
per circuit and per metric. All five rows of a geometry stay together when
forming calibration predictions. For each valid row with prediction p and true
post-layout value y, compute:

- overestimation magnitude `max(0, p-y)`;
- underestimation magnitude `max(0, y-p)`.

Sort each list separately. At alpha=0.25 select the one-based rank
`min(n, ceil((n+1)*0.75))`. Thus n=1000 uses the 751st value in each list. The
preceding 750 values are smaller/equal errors included in that empirical
threshold, not discarded data. `assets/guards.json` stores the resulting pair
`[g_low,g_high]` in the metric's original units. The original calibration JSONs
and target definitions are also retained for provenance. No online recalibration
is performed during search.

For a lower spec limit L use `p-g_low-L`; for an upper limit U use
`U-p-g_high`. Negative values mean the allowance-adjusted prediction violates
the limit. For two-sided rules test both sides. This reserves extra room for
observed prediction error. It does not change point predictions or prove that
every future DE-selected candidate is safe. Correlated PVT rows, adaptive search,
and using cross-fitted residuals preclude treating the nominal level as an
independent all-metric/all-corner signoff guarantee. Usable-row validity is also
different from interval coverage.

## Strategy B scoring

1. Preserve real N1 nonstability items using the fixed per-circuit good-enough
   contract. A nonpositive N1 TT PM is rejected as extreme schematic instability.
2. Hand the four stability items to the five-PVT TabPFN values with directional
   allowances, without also imposing N1's four stability limits in the fitness.
3. Count failing **items** at their worst condition; this is not a failed-corner
   count. Sum normalized negative deficits with the inherited fixed `SCALE` map.
4. Compute minimum relative margin over relevant N1 and adjusted proxy limits:
   lower-side margin `(value-L-g_low)/abs(L)`, upper-side margin
   `(U-value-g_high)/abs(U)` for nonzero limits, with zero N1 allowances.
5. Minimize `[number of failing items, round(deficit,6), -minimum relative margin]`
   lexicographically. Feasible designs can therefore be distinguished by margin.

The bundled routines retain the source arithmetic. The adapter validates batch
identities and scope around them. The P1 helper projects widths on the original
DE box/grid but does not prove full placement, routing, DRC or LVS legality.

## Evidence and limitations

Acceptance replays archived generation-zero batches and scores, then reruns
surrogate inference without new simulation. These checks establish transfer
consistency on the included samples, not a new generalization benchmark.
The three-circuit Strategy B study changed P1 handling and scoring jointly;
its observed endpoint changes cannot isolate the benefit of calibration alone.
SMCNR did not show universal TabPFN point-error superiority. TCFC's six archived
32-slot A/B runs selected identical A/B endpoints in all three arms; its TabPFN
endpoint remained proxy-infeasible. No new selected endpoint PEX/POST signoff
is provided by this package. Changes in the receiving layout/PDK/domain need
additional validation even when all delivery checksums pass.
