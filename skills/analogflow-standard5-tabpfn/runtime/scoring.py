"""Frozen scoring arithmetic extracted from the archived AnalogFlow driver."""
import math

SCALE = {"gain_db": 10.0, "gbw_hz": 2.5e5, "pm_min_deg": 5.0, "gm_db": 2.0, "s_m": 0.05, "m_t": 0.05,
         "vos_sys_v": 5e-5, "cmrr_db": 9.0, "psrp_db": 9.0, "psrn_db": 9.0, "psrr_db": 9.0, "power_mw": 0.05,
         "sr_v_per_us": 0.05, "settling_s": 2e-7, "foml": 10.0, "foms": 50.0, "tc_per_c": 1e-5}

STAB = ("pm_min_deg", "gm_db", "s_m", "m_t")

TT_CORNER = "tt_1p80V_27C"

TABPFN_INPUT_METRICS = ("gain_db", "gbw_hz", "pm_min_deg", "gm_db", "power_mw",
                        "psrn_db", "sr_v_per_us", "settling_s")

TABPFN_LOG_INPUT_METRICS = frozenset(("gbw_hz", "power_mw", "sr_v_per_us", "settling_s"))

def mark_measurement_failures(judge_result):
    """Carry exam-level measurement failures into per-corner rows before good-enough scoring."""
    if not isinstance(judge_result, dict):
        return judge_result
    per_corner = judge_result.get("per_corner")
    if not isinstance(per_corner, dict):
        return judge_result
    for check in judge_result.get("checks", []):
        if not isinstance(check, dict) or check.get("group") != "measurement":
            continue
        for corner in check.get("fail_corners") or []:
            if corner in per_corner and isinstance(per_corner[corner], dict):
                per_corner[corner].setdefault("_measurement_fail", []).append(check.get("item"))
    return judge_result

def extract_tabpfn_tt_metrics(judge_result, contract):
    """Return a complete, trusted TT8 row or an empty mapping for a candidate-level rejection."""
    from .goodenough import corner_valid
    per_corner = judge_result.get("per_corner") if isinstance(judge_result, dict) else None
    tt = per_corner.get(TT_CORNER) if isinstance(per_corner, dict) else None
    if not isinstance(tt, dict) or not corner_valid(tt, contract):
        return {}
    values = {}
    for name in TABPFN_INPUT_METRICS:
        value = tt.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return {}
        if name in TABPFN_LOG_INPUT_METRICS and value <= 0:
            return {}
        values[name] = float(value)
    return values

def _margin2(per_corner, item, rule, guard, contract):
    """Smallest margin of an item over the valid corners with a separate guard on each side of its rule."""
    from .goodenough import corner_valid
    lo_g, hi_g = float(guard[0]), float(guard[1])
    ms = []
    for c, m in per_corner.items():
        v = m.get(item)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v != v:
            continue
        if item in set(contract.get("ac_items", [])) and not corner_valid(m, contract):
            continue
        if "min" in rule:
            ms.append(v - rule["min"] - lo_g)
        if "max" in rule:
            ms.append(rule["max"] - v - hi_g)
    return min(ms) if ms else None

def fitness_of(mode, fails, deficit, m_min=None) -> list:
    """The fitness tuple, compared lexicographically and MINIMISED.  Static in every mode (the user's sizing rule,
    2026-10-06): a function of this point's own measured worsts against the FIXED gate lines -- never a group
    mean, a population normalisation or a drift term.

      sum (default)   [failing items, normalised deficit]
      nominal_first   [nominal failures, RC-pair failures, deficit]   -- 1.6.0
      m_min           [failing items, deficit, -m_min]                -- 1.16.0

    1.16.0's third key is what `sum` is missing: once nothing fails, `sum` is [0, 0.0] for EVERY feasible point,
    the search has no gradient left and stops at whichever feasible point came first.  That is how amp_tcfc
    shipped a 33-corner verdict with zero violations while sitting 0.274 dB off the 10 dB gain-margin line
    (2.74 pct of it) and holding 85.06 pct of its bandwidth margin (card K47).  Wherever two points differ on
    failures or on deficit the ordering is identical to `sum`: m_min only breaks the ties `sum` cannot see.
    """
    if mode == "nominal_first":
        n_rc = sum(1 for f in fails if f.startswith(("rc_", "skew:")))
        return [len(fails) - n_rc, n_rc, round(deficit, 6)]
    if mode in ("m_min", "strategy_b"):
        return [len(fails), round(deficit, 6), -(m_min if m_min is not None else -1e9)]
    return [len(fails), round(deficit, 6)]

def ge_items(per_corner, contract, only=None, guards=None):
    """Good-enough items; `guards` {item: margin the item must keep} -- the measured bias + conformal radius of the
    predictor at hand (N2E per layout strategy), so a prediction that only just passes counts as failing."""
    from .goodenough import judge as ge_judge
    g = ge_judge(per_corner, None, contract)
    guards = guards or {}
    fails, deficit = [], 0.0
    for k, it in g["items"].items():
        if only is not None and k not in only:
            continue
        gd = guards.get(k, 0.0)
        if isinstance(gd, (list, tuple)):     # [below min, above max]: a two-sided rule's residuals differ by side
            m, gd, guarded = _margin2(per_corner, k, it["rule"], gd, contract), 0.0, True
        else:
            m, gd = it.get("margin"), float(gd)
            guarded = bool(gd)
        if it["status"] == "fail" or (guarded and m is not None and m - gd < 0):
            fails.append(k)
            if m is not None and math.isfinite(m):
                deficit += abs(min(0.0, m - gd)) / SCALE.get(k, 1.0)
            else:
                deficit += 1.0
    return g, fails, deficit

def _strategy_b_relative_margin(per_corner, contract, items, guards):
    """Smallest guarded relative margin across the measured corners and selected items."""
    from .goodenough import corner_valid
    margins = []
    for item in items:
        rule = contract.get("performance", {}).get(item) or contract.get("stability", {}).get(item)
        if not rule:
            continue
        guard = guards.get(item, 0.0)
        low, high = (guard if isinstance(guard, (list, tuple)) else (guard, guard))
        for metrics in per_corner.values():
            if item in contract.get("ac_items", []) and not corner_valid(metrics, contract):
                continue
            value = metrics.get(item)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                continue
            if "min" in rule and rule["min"]:
                margins.append((value - rule["min"] - low) / abs(rule["min"]))
            if "max" in rule and rule["max"]:
                margins.append((rule["max"] - value - high) / abs(rule["max"]))
    return min(margins) if margins else None

def strategy_b_score(n1_per_corner, proxy_per_corner, contract, guards, backend,
                     expected_proxy_corners=None):
    """Transfer the four stability items to a guarded proxy; keep N1 as the source for other items."""
    if backend not in ("none", "n2e", "tabpfn"):
        raise ValueError("Strategy B requires an explicit three-arm backend")
    g_all, all_fails, all_deficit = ge_items(n1_per_corner, contract)
    if backend == "none":
        margin = _strategy_b_relative_margin(n1_per_corner, contract, g_all["items"], {})
        return {"fails": all_fails, "deficit": all_deficit,
                "combined_guarded_m_min": margin,
                "fitness": fitness_of("strategy_b", all_fails, all_deficit, margin),
                "n1_stability_diagnostic_fails": [x for x in all_fails if x in STAB]}
    nonstable = set(g_all["items"]) - set(STAB)
    _, n1_fails, n1_deficit = ge_items(n1_per_corner, contract, only=nonstable)
    tt = n1_per_corner.get(TT_CORNER, {})
    pm = tt.get("pm_min_deg") if isinstance(tt, dict) else None
    if isinstance(pm, bool) or not isinstance(pm, (int, float)) or not math.isfinite(pm) or pm <= 0:
        raise ValueError("extreme schematic instability: N1 TT phase margin must be positive")
    if not isinstance(proxy_per_corner, dict) or not proxy_per_corner:
        raise ValueError("missing guarded stability proxy")
    if expected_proxy_corners is not None and set(proxy_per_corner) != set(expected_proxy_corners):
        raise ValueError("proxy corner axis mismatch")
    from .goodenough import corner_valid
    for pvt, values in proxy_per_corner.items():
        if not isinstance(values, dict) or not corner_valid(values, contract):
            raise ValueError(f"invalid proxy measurement at {pvt}")
        for item in STAB:
            value = values.get(item)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"missing proxy {item} at {pvt}")
    _, proxy_fails, proxy_deficit = ge_items(proxy_per_corner, contract, only=set(STAB), guards=guards)
    m_n1 = _strategy_b_relative_margin(n1_per_corner, contract, nonstable, {})
    m_proxy = _strategy_b_relative_margin(proxy_per_corner, contract, STAB, guards)
    if m_proxy is None:
        raise ValueError("no guarded stability margin")
    combined = min(x for x in (m_n1, m_proxy) if x is not None)
    fails = n1_fails + [f"{backend}:{item}" for item in proxy_fails]
    deficit = n1_deficit + proxy_deficit
    return {"fails": fails, "deficit": deficit, "combined_guarded_m_min": combined,
            "fitness": fitness_of("strategy_b", fails, deficit, combined),
            "n1_nonstability_fails": n1_fails, "n1_nonstability_deficit": n1_deficit,
            "n1_nonstability_m_min": m_n1, "proxy_stability_fails": proxy_fails,
            "proxy_stability_deficit": proxy_deficit, "proxy_guarded_m_min": m_proxy,
            "n1_stability_diagnostic_fails": [x for x in all_fails if x in STAB]}
