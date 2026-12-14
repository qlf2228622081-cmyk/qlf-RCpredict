"""Good-enough judge (contracts/goodenough_v1.yaml, goodenough_v2.yaml): a pure function of a signoff report's raw
per-corner metrics.

The exam judge (bench/ah_bench) stays the exam; the good-enough contracts are the relaxed lines reported next to it
(PLAN_layout_redesign_20261009 section 1.2; v2 = PROMPT_continue_pm_mim_20261012 2.1: stability identical, some
performance lines relaxed further).  Same per-corner metric names as signoff v2 (judge_result.json per_corner).  Per
item: worst value and corner over the evaluated corners, pass / fail / no_value, and the corners that fail.  A corner
whose measurement-validity rules fail contributes no AC value (no_value: "not measured", never "design failed"); a
missing metric is no_value too, so a tt-only report is judged on what it measured.

  python -m analog_harness goodenough JUDGE_RESULT.json [...] [--contract v1|v2|all] [--json]
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path
from typing import Dict, Optional

import yaml

ROOT = Path(__file__).resolve().parents[1]

CONTRACTS = {"v1": ROOT / "contracts" / "goodenough_v1.yaml", "v2": ROOT / "contracts" / "goodenough_v2.yaml"}
CONTRACT = CONTRACTS["v2"]        # the gate (user, 2026-10-13); v1 is still judged and reported next to it


def contracts_for(circuit: Optional[str] = None) -> Dict[str, Path]:
    """The contracts of one circuit, keyed without the `goodenough_` prefix (2026-10-15, second circuit: the
    amp_smcnr contracts live next to the amp_nmcnr ones and are told apart by their `circuit:` field).
    circuit None = the amp_nmcnr pair, i.e. exactly what this module judged before."""
    if circuit is None:
        return dict(CONTRACTS)
    out = {}
    for p in sorted((ROOT / "contracts").glob("goodenough_*.yaml")):
        with open(p, "r", encoding="utf-8") as fh:
            c = yaml.safe_load(fh)
        if c.get("circuit", "amp_nmcnr") == circuit:
            out[str(c.get("contract", p.stem)).replace("goodenough_", "")] = p
    return out or dict(CONTRACTS)


def contract_path(name=None) -> Path:
    """v1 | v2 | smcnr_v2 | goodenough_<name> | a path (None = the gate, amp_nmcnr v2)."""
    if name is None or name == "":
        return CONTRACT
    key = str(name).replace("goodenough_", "")
    if key in CONTRACTS:
        return CONTRACTS[key]
    for named in (ROOT / "contracts" / f"goodenough_{key}.yaml", ROOT / "contracts" / f"{key}.yaml"):
        if named.exists():                 # 2026-10-15: also a search line next to the gates (search_*.yaml)
            return named
    return Path(name)


def load_contract(path=None) -> dict:
    with open(contract_path(path), "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _num(v) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def rule_ok(value, rule: dict) -> Optional[bool]:
    """True / False, or None when the value is missing.  min/max inclusive; eq exact (bools and ints)."""
    if value is None:
        return None
    if "eq" in rule:
        return value == rule["eq"]
    v = _num(value)
    if v is None:
        return None
    if "min" in rule and v < rule["min"]:
        return False
    if "max" in rule and v > rule["max"]:
        return False
    return True


def _worse(rule: dict, a: float, b: float) -> bool:
    """a is worse than b under the rule (for the worst-corner pick)."""
    if "min" in rule and "max" in rule:                      # two-sided (PM): distance outside / to the band
        lo, hi = rule["min"], rule["max"]
        da = min(a - lo, hi - a)
        db = min(b - lo, hi - b)
        return da < db
    if "min" in rule:
        return a < b
    return a > b


def margin(value, rule: dict) -> Optional[float]:
    """Signed distance to the limit in the metric's own unit (>= 0 passes); None for eq rules / missing."""
    v = _num(value)
    if v is None or "eq" in rule:
        return None
    if math.isinf(v):
        return math.inf if ("max" in rule and v < 0) or ("min" in rule and v > 0) else -math.inf
    ms = []
    if "min" in rule:
        ms.append(v - rule["min"])
    if "max" in rule:
        ms.append(rule["max"] - v)
    return min(ms)


def relative_margin(worst, rule: dict) -> Optional[float]:
    """`margin` divided by the limit it is measured against -- the margin in units of the line itself.

    Why a relative one exists next to `margin`: the absolute margins of different items are not comparable
    (0.27 dB of gain margin against 850 kHz of bandwidth), so "which item is tightest" cannot be read off them.
    Measured on amp_tcfc's signed-off 33-corner verdict, the relative margins spread from 2.74 pct (gm_db, 0.274
    dB off a 10 dB line) to 85.06 pct (gbw_hz) -- the circuit had spent its budget on the item that needed it
    least (card K47).

    A two-sided rule is scored on BOTH sides and keeps the tighter one, each side normalised by its own limit, so
    pm_min_deg 83.59 deg in a 45..90 band reads 7.12 pct off the upper bound and not 85.8 pct off the lower.
    `eq` rules have no distance to a limit and a limit of 0 has no scale: both return None.
    """
    v = _num(worst)
    if v is None or "eq" in rule or math.isinf(v):
        return None
    ms = []
    for key, sign in (("min", +1), ("max", -1)):
        if key not in rule:
            continue
        lim = float(rule[key])
        if lim == 0:
            return None
        ms.append(sign * (v - lim) / abs(lim))
    return min(ms) if ms else None


def m_min(res: dict) -> tuple:
    """(smallest relative margin over the judged items, the item it belongs to) -- `None, None` if nothing scores.

    The objective of PROMPT_margin_rebalance_20261023: one number for "how much room does this design have
    everywhere", as opposed to the exam score, which sums deficits and so cannot tell a design whose every item
    holds 20 pct from one holding 2.7 pct on one item and 85 pct on another.  Items are the ones `judge` put in
    `res["items"]`, so a pre-layout verdict scores what it measured (no area item, for instance).
    """
    scored = [(relative_margin(d.get("worst"), d.get("rule") or {}), k) for k, d in (res.get("items") or {}).items()]
    scored = [(v, k) for v, k in scored if v is not None]
    if not scored:
        return None, None
    v, k = min(scored)
    return v, k


def corner_valid(metrics: dict, contract: dict) -> bool:
    """Is this corner's AC measurement trustworthy?

    2026-10-21: `_measurement_fail` is the escape hatch for a gap this round found on amp_tcfc.  The exam judge
    computes the five measurement-validity rules from the raw deck data and reports them per ITEM with the corners
    that failed; the per-corner metric table it hands on does NOT carry them.  So `metrics.get(k)` was None for
    every one of them, rule_ok returned None, "is not False" held, and EVERY corner came out valid -- i.e. the
    invalidation this function exists for never fired.  On amp_tcfc's 33-corner signoff the exam flagged
    max_phase_step_deg > 90 deg at four -25 C corners while the gate counted their PM / GM / gain as valid.
    judge_result_file now fills `_measurement_fail` from the exam's own fail_corners.
    """
    if metrics.get("_measurement_fail"):
        return False
    return all(rule_ok(metrics.get(k), r) is not False for k, r in contract["measurement"].items())


def judge(per_corner: Dict[str, dict], area_um2: Optional[float] = None, contract: Optional[dict] = None,
          evaluation_scope: str = "legacy") -> dict:
    """Verdict of the good-enough contract on raw per-corner metrics.

    Returns {verdict: GOOD_ENOUGH | NOT_ENOUGH | INCOMPLETE, items: {item: {...}}, failing: [...], no_value: [...],
    invalid_corners: [...]} where verdict is NOT_ENOUGH as soon as one evaluated item fails, INCOMPLETE when nothing
    fails but an item has no value at any corner."""
    if evaluation_scope not in ("legacy", "electrical"):
        raise ValueError(f"unknown evaluation scope: {evaluation_scope}")
    c = contract or load_contract()
    ac = set(c.get("ac_items", []))
    valid = {k: corner_valid(m, c) for k, m in per_corner.items()}
    items = {}
    for group in ("performance", "stability"):
        for item, rule in c[group].items():
            rule = {k: v for k, v in rule.items() if k in ("min", "max", "eq")}
            worst, wc, fails, missing, n = None, None, [], [], 0
            for corner, m in sorted(per_corner.items()):
                v = m.get(item)
                if item in ac and not valid[corner]:
                    v = None
                ok = rule_ok(v, rule)
                if ok is None:
                    missing.append(corner)
                    continue
                n += 1
                if not ok:
                    fails.append(corner)
                fv = _num(v)
                if fv is not None and (worst is None or _worse(rule, fv, worst)):
                    worst, wc = fv, corner
                elif fv is None and worst is None and not ok:
                    worst, wc = v, corner
            status = "no_value" if n == 0 else ("fail" if fails else "pass")
            items[item] = {"group": group, "rule": rule, "status": status, "worst": worst, "worst_corner": wc,
                           "margin": margin(worst, rule) if worst is not None else None, "fail_corners": fails,
                           "n_corners": n, "missing_corners": missing}
    if area_um2 is not None and evaluation_scope == "legacy":
        rule = {k: v for k, v in c["area"]["gds_bbox_um2"].items() if k in ("min", "max")}
        ok = rule_ok(area_um2, rule)
        items["gds_bbox_um2"] = {"group": "area", "rule": rule, "status": "pass" if ok else "fail", "worst": area_um2,
                                 "worst_corner": None, "margin": margin(area_um2, rule), "fail_corners": [],
                                 "n_corners": 1, "missing_corners": []}
    failing = [k for k, v in items.items() if v["status"] == "fail"]
    no_value = [k for k, v in items.items() if v["status"] == "no_value"]
    verdict = "NOT_ENOUGH" if failing else ("INCOMPLETE" if no_value else "GOOD_ENOUGH")
    out = {"contract": c["version"], "verdict": verdict, "failing": failing, "no_value": no_value,
            "invalid_corners": sorted(k for k, ok in valid.items() if not ok), "n_corners": len(per_corner),
            "items": items}
    if evaluation_scope == "electrical":
        out["evaluation_scope"] = evaluation_scope
    return out


def judge_result_file(path, area_um2: Optional[float] = None, contract: Optional[dict] = None,
                      corners: Optional[list] = None, evaluation_scope: str = "legacy") -> dict:
    """Judge a signoff v2 judge_result.json (exam judge output, pre- or post-layout).  The GDS area is taken from
    the exam's area check when present; `corners` restricts the judged set (e.g. tt only of a full21 presim)."""
    jr = json.load(open(path, "r", encoding="utf-8"))
    if corners:
        jr["per_corner"] = {k: v for k, v in jr["per_corner"].items() if k in set(corners)}
    # 2026-10-21: carry the exam's measurement-validity verdict INTO the per-corner table, per corner.  The exam
    # reports those five rules per item (with the corners that failed) and not per corner, so without this the
    # gate's corner_valid had nothing to read and no corner was ever invalidated (see corner_valid).
    for chk in jr.get("checks", []):
        if chk.get("group") != "measurement":
            continue
        for c in chk.get("fail_corners") or []:
            if c in jr["per_corner"]:
                jr["per_corner"][c].setdefault("_measurement_fail", []).append(chk.get("item"))
    if area_um2 is None:
        for chk in jr.get("checks", []):
            if chk.get("item") == "gds_bbox_um2" and _num(chk.get("worst")) is not None:
                area_um2 = float(chk["worst"])
    out = judge(jr["per_corner"], area_um2, contract, evaluation_scope=evaluation_scope)
    out["source"] = str(path)
    out["exam_verdict"] = jr.get("verdict")
    out["fidelity"] = jr.get("fidelity")
    return out


def judge_all(per_corner: Dict[str, dict], area_um2: Optional[float] = None,
              circuit: Optional[str] = None, evaluation_scope: str = "legacy") -> Dict[str, dict]:
    """Verdict of every good-enough contract of the circuit (amp_nmcnr: v1, v2) on the same raw metrics."""
    return {k: judge(per_corner, area_um2, load_contract(p), evaluation_scope=evaluation_scope)
            for k, p in contracts_for(circuit).items()}


def compare_per_corner(a: Dict[str, dict], b: Dict[str, dict], items=None) -> dict:
    """What ONE layout edit did, measured at the SAME corner: per item, max and median |b - a| over the corners
    both runs measured, plus the corner the max is at.

    Use this and NOT the two judge()s' worst values whenever two variants of one sizing are compared.  A worst
    value is a worst over the VALID corners, and an edit can change which corners are valid: card K35, measured
    on amp_tcfc's guard ring (e13 R00218 vs R00261).  There the exam's AC validity check max_phase_step_deg sat
    within 2.5 deg of its 90 deg limit on three cold corners, the ring's body-tie capacitance tipped all three,
    and the gate's PSRN worst moved -0.45 dB -- 12.6 pct of that item's margin -- while PSRN at every single
    corner moved at most 0.0014 dB.  Comparing worsts across variants invents changes the circuit never made.

    `a`, `b`: per_corner dicts (judge_result.json's "per_corner").  Returns
    {n_corners_compared, corners, items {item: {max_abs, at_corner, median_abs, n}}}.
    """
    common = sorted(set(a) & set(b))
    keys = list(items) if items else sorted({k for c in common for k in a[c]} & {k for c in common for k in b[c]})
    out = {"n_corners_compared": len(common), "corners": common, "items": {}}
    for it in keys:
        ds = [(abs(float(b[c][it]) - float(a[c][it])), c) for c in common
              if isinstance(a[c].get(it), (int, float)) and isinstance(b[c].get(it), (int, float))
              and not isinstance(a[c][it], bool) and not isinstance(b[c][it], bool)]
        if not ds:
            continue
        mx = max(ds)
        out["items"][it] = {"max_abs": mx[0], "at_corner": mx[1],
                            "median_abs": statistics.median([d[0] for d in ds]), "n": len(ds)}
    return out


def summary_rows(res: dict) -> list:
    """(item, status, worst, worst_corner) for the report tables, failing items first."""
    order = {"fail": 0, "no_value": 1, "pass": 2}
    return sorted(((k, v["status"], v["worst"], v["worst_corner"]) for k, v in res["items"].items()),
                  key=lambda r: (order[r[1]], r[0]))


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="ah goodenough")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--contract", default="all", help="v1 | v2 | all | a contract path")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    names = list(CONTRACTS) if a.contract == "all" else [a.contract]
    for f in a.files:
        rs = {n: judge_result_file(f, contract=load_contract(n)) for n in names}
        if a.json:
            print(json.dumps(rs if len(rs) > 1 else rs[names[0]], indent=1, default=str))
            continue
        r0 = rs[names[0]]
        print(f"{f}: exam {r0['exam_verdict']}, {r0['fidelity']}, {r0['n_corners']} corners, "
              f"invalid {r0['invalid_corners']}")
        for n, r in rs.items():
            print(f"  {r['contract']}: {r['verdict']}")
            for k, st, w, wc in summary_rows(r):
                if st != "pass":
                    print(f"     {st:8s} {k:24s} worst {w} @ {wc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
