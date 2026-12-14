"""Frozen-context, one-generation TabPFN runner for sizing_de_local.

This command is intentionally explicit: it accepts only a sealed context whose
rows contain standard RC and all five PVTs, verifies source hashes, and returns
predictions only.  It does not evaluate fitness or select designs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import time
from pathlib import Path

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PVT = ("tt_1p80V_27C", "fs_1p98V_125C", "ss_1p62V_m25C",
       "ff_1p98V_m25C", "sf_1p62V_125C")
CONDITIONS = tuple(("standard", pvt) for pvt in PVT)
SOURCE_METRICS = ("gain_db", "gbw_hz", "psrp_db", "psrn_db", "cmrr_db", "vos_sys_v",
                  "tc_per_c", "settling_s", "sr_v_per_us", "power_mw", "pm_min_deg",
                  "gm_db", "s_m", "m_t")
INPUT_METRICS = ("gain_db", "gbw_hz", "pm_min_deg", "gm_db", "power_mw",
                 "psrn_db", "sr_v_per_us", "settling_s")
RISK_METRICS = ("pm_min_deg", "gm_db", "s_m", "m_t")
LOG_INPUT_METRICS = frozenset(("gbw_hz", "power_mw", "sr_v_per_us", "settling_s"))
METRIC_INDEX = {name: index for index, name in enumerate(SOURCE_METRICS)}
ALIASES = {"NMCNR": "amp_nmcnr", "SMCNR": "amp_smcnr", "Cascode": "amp_cascode_miller", "TCFC": "amp_tcfc"}
FLOW_ALIASES = {flow_id: circuit for circuit, flow_id in ALIASES.items()}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def geometry_key(sizing: dict) -> str:
    values = {key: float(format(float(value), ".12g"))
              for key, value in sorted(sizing.items()) if key not in ("I_Ib", "Ib")}
    payload = json.dumps(values, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def geometry_keys_from_matrix(x: np.ndarray, train_map: np.ndarray, sizing_names: list[str],
                              n_designs: int) -> list[str]:
    """Hash the actual per-design sizing columns in their locked design-index order."""
    keys = []
    for design_idx in range(n_designs):
        rows = np.flatnonzero(train_map[:, 0] == design_idx)
        if not len(rows):
            raise ValueError(f"context has no rows for design index {design_idx}")
        sizing_rows = np.asarray(x[rows, :len(sizing_names)], dtype=np.float64)
        if not np.isfinite(sizing_rows).all() or not np.all(sizing_rows == sizing_rows[0]):
            raise ValueError(f"sizing columns vary within design index {design_idx}")
        keys.append(geometry_key(dict(zip(sizing_names, sizing_rows[0].tolist()))))
    return keys


def _check_geometry_lock(entry: dict, x: np.ndarray, train_map: np.ndarray, n_designs: int) -> list[str]:
    expected = entry.get("geometry")
    if not isinstance(expected, list) or len(expected) != n_designs or len(set(expected)) != n_designs:
        raise ValueError("context geometry lock must contain one unique identity per design")
    actual = geometry_keys_from_matrix(x, train_map, entry["sizing_names"], n_designs)
    if actual != expected or set(actual) != set(expected):
        raise ValueError("computed sizing geometry identities differ from the manifest geometry lock")
    return actual


def _resolve(repo_relative: str) -> Path:
    path = (PROJECT_ROOT / repo_relative).resolve()
    if not path.is_relative_to(PROJECT_ROOT.resolve()):
        raise ValueError("manifest assets must resolve inside the repository")
    return path




def query_features(sizing: dict, tt_metrics: dict, sizing_names: list[str],
                   conditions: list[tuple[str, str]] | tuple[tuple[str, str], ...]) -> np.ndarray:
    """Build one candidate's contract-ordered sizing+TT8+standard-RC/PVT rows."""
    if tuple(tuple(item) for item in conditions) != CONDITIONS:
        raise ValueError("queries are locked to standard RC x five PVT conditions")
    if not isinstance(sizing, dict) or not all(name in sizing for name in sizing_names):
        raise ValueError("candidate sizing does not match the frozen feature order")
    if not isinstance(tt_metrics, dict) or set(tt_metrics) != set(INPUT_METRICS):
        raise ValueError("candidate N1-TT inputs differ from the frozen eight-metric contract")
    sizing_values = []
    for name in sizing_names:
        value = float(sizing[name])
        if not math.isfinite(value):
            raise ValueError(f"non-finite sizing feature {name}")
        sizing_values.append(value)
    tt_values = []
    for name in INPUT_METRICS:
        value = float(tt_metrics[name])
        if not math.isfinite(value):
            raise ValueError(f"non-finite N1-TT metric {name}")
        if name in LOG_INPUT_METRICS:
            if value <= 0:
                raise ValueError(f"log-transformed N1-TT metric must be positive: {name}")
            value = math.log10(value)
        tt_values.append(value)
    base = [*sizing_values, *tt_values]
    rows = []
    for _rc, pvt in conditions:
        rows.append([*base, 1.0, 0.0, 0.0, 0.0, 0.0,
                     *(float(corner == pvt) for corner in PVT)])
    return np.asarray(rows, dtype=np.float64)


def validate_context_arrays(entry: dict, arrays: dict[str, np.ndarray]) -> None:
    """Check the full standard-five row contract before model setup or CUDA use."""
    x = np.asarray(arrays.get("X"))
    y = np.asarray(arrays.get("Y"))
    train_map = np.asarray(arrays.get("train_map"))
    names = entry.get("sizing_names")
    if not isinstance(names, list) or not names:
        raise ValueError("context is missing its frozen sizing feature order")
    n_designs = entry.get("designs")
    rows = entry.get("rows")
    if isinstance(n_designs, bool) or not isinstance(n_designs, int) or n_designs <= 0 or \
            rows != n_designs * 5 or entry.get("rows_per_design") != 5:
        raise ValueError("context design and row counts differ from the sealed five-PVT lock")
    if entry.get("input_metrics") != list(INPUT_METRICS) or \
            entry.get("risk_metrics") != list(RISK_METRICS):
        raise ValueError("context input/target metric axes differ from the task-specific frozen contract")
    expected_width = len(names) + len(INPUT_METRICS) + 5 + 5
    if x.shape != (rows, expected_width) or y.shape != (rows, len(RISK_METRICS)) or \
            train_map.shape != (rows, 3):
        raise ValueError("context row count must equal the locked designs x five standard-RC PVT rows")
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("context contains non-finite values")
    if len(np.unique(train_map[:, 0])) != n_designs or \
            not np.array_equal(np.unique(train_map[:, 0]), np.arange(n_designs)):
        raise ValueError("context design identity axis differs from the manifest design count")
    if not np.array_equal(train_map[:, 1], np.zeros(rows, dtype=train_map.dtype)):
        raise ValueError("non-standard RC rows are prohibited in this TabPFN context")
    if set(train_map[:, 2].tolist()) != set(range(5)):
        raise ValueError("context does not cover all five PVT angles")
    counts = np.zeros((n_designs, 5), dtype=np.int16)
    for design_idx, rc_idx, pvt_idx in train_map:
        if not 0 <= int(design_idx) < n_designs or int(rc_idx) != 0 or not 0 <= int(pvt_idx) < 5:
            raise ValueError("context train_map contains unsupported RC/PVT identities")
        counts[int(design_idx), int(pvt_idx)] += 1
    if not np.all(counts == 1):
        raise ValueError("each context design must have exactly one row at each standard-RC PVT")
    _check_geometry_lock(entry, x, train_map, n_designs)
    rc_start = len(names) + len(INPUT_METRICS)
    rc_slice = x[:, rc_start:rc_start + 5]
    pvt_slice = x[:, rc_start + 5:rc_start + 10]
    if not np.all(np.isin(rc_slice, (0, 1))) or not np.all(rc_slice.sum(axis=1) == 1) or \
            not np.all(rc_slice[:, 0] == 1):
        raise ValueError("feature matrix contains non-standard RC condition features")
    if not np.all(np.isin(pvt_slice, (0, 1))) or not np.all(pvt_slice.sum(axis=1) == 1) or \
            not np.array_equal(np.argmax(pvt_slice, axis=1), train_map[:, 2]):
        raise ValueError("PVT features differ from the context row identity map")


def _load_manifest(path: Path, expected_sha256: str) -> tuple[dict, str]:
    if not path.is_file():
        raise ValueError("context manifest does not exist")
    observed = sha256(path)
    if observed != expected_sha256:
        raise ValueError("context manifest SHA256 mismatch")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("state") != "SEALED_STANDARD_RC_FIVE_CONTEXTS" or \
            manifest.get("condition_scope") != "standard_RC_x_five_PVT_only":
        raise ValueError("context manifest is not sealed to standard RC five-PVT records")
    if tuple(manifest.get("pvt", [])) != PVT or manifest.get("rc") != ["standard"]:
        raise ValueError("context manifest RC/PVT scope mismatch")
    if manifest.get("input_metrics") != list(INPUT_METRICS) or \
            manifest.get("risk_metrics") != list(RISK_METRICS):
        raise ValueError("context manifest does not match the eight-input/four-risk metric contract")
    return manifest, observed


def resolve_checkpoint(manifest: dict, model_path=None) -> Path:
    """Resolve a user-owned local file; never download or select another model."""
    checkpoint = manifest['checkpoint']
    if checkpoint.get('source') != 'external_local':
        raise ValueError('this delivery requires an external local checkpoint')
    env_var = checkpoint['env_var']
    selected = model_path if model_path is not None else os.environ.get(env_var)
    if selected is None or not str(selected).strip():
        raise ValueError(f'provide --model-path or set {env_var} to your fixed local TabPFN weight')
    path = Path(selected).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f'local checkpoint must be an existing regular file: {path}')
    if sha256(path) != checkpoint['sha256']:
        raise ValueError('local TabPFN checkpoint SHA256 mismatch; the frozen 3.5 checkpoint is required')
    return path


def _load_circuit_context(manifest_path: Path, manifest: dict, circuit: str, model_path=None):
    circuit_id = _context_circuit_id(circuit, manifest)
    entry = manifest["circuits"][circuit_id]
    geometry = entry.get("geometry")
    if not isinstance(geometry, list) or len(geometry) != entry.get("designs") or \
            len(set(geometry)) != entry.get("designs"):
        raise ValueError("context manifest requires one unique geometry identity per locked design")
    context_path = _resolve(entry["context_path"])
    if sha256(context_path) != entry["context_sha256"]:
        raise ValueError("standard-five context archive SHA256 mismatch")
    with np.load(context_path, allow_pickle=False) as z:
        arrays = {key: z[key] for key in ("X", "Y", "train_map")}
    validate_context_arrays(entry, arrays)
    checkpoint = resolve_checkpoint(manifest, model_path)
    return circuit_id, entry, arrays, checkpoint


def _context_circuit_id(circuit: str, manifest: dict) -> str:
    circuits = manifest.get("circuits", {})
    if circuit in circuits:
        return circuit
    circuit_id = ALIASES.get(circuit) if circuit in ALIASES else FLOW_ALIASES.get(circuit)
    if circuit_id in circuits:
        return circuit_id
    raise ValueError(f"unsupported TabPFN circuit: {circuit}")


def _prediction_identity(manifest: dict, circuit_id: str, entry: dict) -> str:
    identity = {"model": manifest["model"], "checkpoint_sha256": manifest["checkpoint"]["sha256"],
                "context_sha256": entry["context_sha256"],
                "source_sha256": entry["source_sha256"],
                "source_lock_sha256": entry["source_lock_sha256"],
                "contract_sha256": entry["contract_sha256"], "circuit": circuit_id,
                "input_metrics": manifest["input_metrics"],
                "risk_metrics": manifest["risk_metrics"],
                "rc": manifest["rc"], "pvt": manifest["pvt"]}
    return hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def run(request_path: Path, response_path: Path, manifest_path: Path, expected_sha256: str, model_path=None) -> dict:
    started = time.monotonic()
    request = json.loads(request_path.read_text(encoding="utf-8"))
    if request.get("schema") != "ah_tabpfn_feedback_generation.v1":
        raise ValueError("unsupported TabPFN batch request schema")
    request_body = {key: value for key, value in request.items() if key != "request_id"}
    expected_request_id = hashlib.sha256(json.dumps(
        request_body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
    if request.get("request_id") != expected_request_id:
        raise ValueError("TabPFN batch request identity mismatch")
    if tuple(tuple(x) for x in request.get("conditions", [])) != CONDITIONS or \
            request.get("input_metrics") != list(INPUT_METRICS) or \
            request.get("metrics") != list(RISK_METRICS):
        raise ValueError("request differs from the locked standard-five / TT8-to-stability4 contract")
    manifest, manifest_sha = _load_manifest(manifest_path, expected_sha256)
    if request.get("expected_context_manifest_sha256") != manifest_sha:
        raise ValueError("request context-manifest identity mismatch")
    circuit_id, entry, arrays, checkpoint = _load_circuit_context(
        manifest_path, manifest, request.get("circuit"), model_path)
    candidates = request.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("nonempty candidate generation required")
    candidate_ids = [item.get("candidate_id") for item in candidates if isinstance(item, dict)]
    if len(candidate_ids) != len(candidates) or len(candidate_ids) != len(set(candidate_ids)):
        raise ValueError("candidate IDs must be present and unique before inference")
    queries, candidate_keys = [], []
    context_geometry = set(entry["geometry"])
    for candidate in candidates:
        candidate_id, sizing_key = candidate.get("candidate_id"), candidate.get("sizing_key")
        if not isinstance(candidate_id, str) or not candidate_id or not isinstance(sizing_key, str) or not sizing_key:
            raise ValueError("each candidate requires a stable ID and sizing identity")
        sizing = candidate.get("sizing", {})
        if geometry_key(sizing) in context_geometry:
            raise ValueError(f"candidate geometry overlaps its TabPFN context: {candidate_id}")
        actual_sizing_key = hashlib.sha256(json.dumps(
            sizing, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
        if actual_sizing_key != sizing_key:
            raise ValueError(f"sizing identity mismatch before inference for {candidate_id}")
        query = query_features(sizing, candidate.get("tt_metrics", {}),
                               entry["sizing_names"], CONDITIONS)
        queries.append(query)
        candidate_keys.append((candidate_id, sizing_key))
    query = np.concatenate(queries, axis=0)
    x = arrays["X"].astype(np.float64, copy=False)
    y = arrays["Y"].astype(np.float64, copy=False)
    x_mean, x_scale = x.mean(axis=0), np.maximum(x.std(axis=0), 1e-12)
    y_mean, y_scale = y.mean(axis=0), np.maximum(y.std(axis=0), 1e-12)
    x_norm = (x - x_mean) / x_scale
    y_norm = (y - y_mean) / y_scale
    q_norm = (query - x_mean) / x_scale

    import torch
    import tabpfn
    from tabpfn import TabPFNRegressor
    if not torch.cuda.is_available():
        raise RuntimeError("locked TabPFN runtime requires CUDA")
    torch.set_num_threads(1)
    try:
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    model = manifest["model"]
    if tabpfn.__version__ != model["tabpfn_version"]:
        raise RuntimeError("installed TabPFN version differs from the context manifest")
    input_dtype = np.float64 if entry["input_dtype"] == "float64" else np.float32
    if entry["input_dtype"] not in ("float32", "float64"):
        raise ValueError("unsupported locked input dtype")
    torch.cuda.reset_peak_memory_stats()
    x_model = x_norm.astype(input_dtype)
    y_model = y_norm.astype(input_dtype)
    q_model = q_norm.astype(input_dtype)

    def factory(_target):
        return TabPFNRegressor(model_path=str(checkpoint), n_estimators=int(model["n_estimators"]),
            device="cuda", inference_precision=torch.float32, random_state=int(model["random_state"]),
            n_preprocessing_jobs=1, show_progress_bar=False, memory_saving_mode=True)

    standardized = np.empty((len(q_model), len(RISK_METRICS)), dtype=np.float64)
    for target_idx in range(len(RISK_METRICS)):
        predictor = factory(target_idx)
        predictor.fit(x_model, y_model[:, target_idx])
        target_prediction = np.asarray(predictor.predict(q_model), dtype=np.float64)
        if target_prediction.shape != (len(q_model),) or not np.isfinite(target_prediction).all():
            raise ValueError(f"invalid TabPFN output for risk target {RISK_METRICS[target_idx]}")
        standardized[:, target_idx] = target_prediction
        del predictor
    torch.cuda.synchronize()
    physical = standardized * y_scale + y_mean
    if not np.isfinite(physical).all():
        raise ValueError("nonfinite physical risk prediction")
    predictions = []
    for i, (candidate_id, sizing_key) in enumerate(candidate_keys):
        block = physical[i * len(CONDITIONS):(i + 1) * len(CONDITIONS)]
        predictions.append({"candidate_id": candidate_id, "sizing_key": sizing_key,
            "per_condition": {f"{rc}|{pvt}": {metric: float(block[row, col])
                for col, metric in enumerate(RISK_METRICS)}
                for row, (rc, pvt) in enumerate(CONDITIONS)}})
    response = {"status": "complete", "generation": request["generation"],
        "request_id": request.get("request_id"),
        "context_manifest_sha256": manifest_sha,
        "prediction_identity": _prediction_identity(manifest, circuit_id, entry),
        "circuit": circuit_id, "conditions": [list(x) for x in CONDITIONS],
        "input_metrics": list(INPUT_METRICS), "metrics": list(RISK_METRICS),
        "predictions": predictions,
        "runtime": {"tabpfn": tabpfn.__version__, "torch": torch.__version__,
                    "checkpoint_source": "external_local",
                    "gpu": torch.cuda.get_device_name(0), "fit_calls": len(RISK_METRICS),
                    "query_rows": len(q_norm), "wall_s": time.monotonic() - started,
                    "peak_gpu_gib": torch.cuda.max_memory_allocated() / 2**30}}
    tmp = response_path.with_suffix(response_path.suffix + ".tmp")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(response, ensure_ascii=False, allow_nan=False, indent=1) + "\n")
    os.replace(tmp, response_path)
    return response


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--response", type=Path, required=True)
    parser.add_argument("--context-manifest", type=Path, required=True)
    parser.add_argument("--expected-context-sha256", required=True)
    parser.add_argument("--model-path", type=Path, help="user-owned frozen local checkpoint; otherwise read ANALOGFLOW_TABPFN_MODEL_PATH")
    args = parser.parse_args()
    run(args.request, args.response, args.context_manifest, args.expected_context_sha256, args.model_path)


if __name__ == "__main__":
    main()
