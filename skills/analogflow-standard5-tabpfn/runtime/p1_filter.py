"""Backend-independent, pure P1 width gate and original-box grid projection.

This checks the declared MOS D/S-bar domain, not DRC/LVS or full devgen success.
The domain is an explicitly locked input; legacy runs do not enable it.
"""
import math

EPS = 1e-10  # numerical comparison only; never enlarges a domain by a grid step


def width_violations(values, domain):
    issues = []
    for device in domain['devices']:
        key = device['width_variable']
        width = round(float(values[key]) * float(device['width_scale']), 6)
        if not math.isfinite(width) or (device['separate_ds'] and width < device['finger_min_um'] - EPS):
            issues.append({'instance': device['instance'], 'variable': key,
                           'finger_width_um': width if math.isfinite(width) else None,
                           'minimum_um': device['finger_min_um']})
    return issues


def filter_candidate(values, domain, search_box, steps):
    """Project to the nearest legal grid inside the unchanged original search box.

    Every tunable coordinate is projected independently; ties go to the lower
    grid point. Untuned coordinates are immutable. Empty intersections reject
    the whole slot; there is no retry, random redraw, backend branch or EDA call.
    """
    result = {'accepted': False, 'error': 'p1_illegal_reject', 'vars': dict(values),
              'changes': {}, 'raw_violations': [], 'historical_outside_box': [],
              'reasons': [], 'policy': 'nearest_legal_grid_original_box.v1'}
    if domain.get('schema') != 'p1_legal_domain.circuit.v1':
        raise ValueError('unsupported P1 legal-domain schema')
    required = set(search_box) | set(domain['variables']) | {d['width_variable'] for d in domain['devices']}
    for key in sorted(required):
        if key not in values or not math.isfinite(float(values[key])):
            result['reasons'].append({'variable': key, 'reason': 'missing_or_nonfinite'})
    if result['reasons']:
        return result
    result['raw_violations'] = width_violations(values, domain)
    projected = dict(values)
    for key in sorted(required):
        value = float(values[key])
        rule = domain['variables'].get(key, {})
        if key not in search_box:
            fixed_step = float(steps.get(key, rule.get('step', 0)) or 0)
            off_grid = fixed_step and abs(value / fixed_step - round(value / fixed_step)) > EPS
            if value < rule.get('minimum', -math.inf) - EPS or off_grid:
                result['reasons'].append({'variable': key, 'reason': 'untuned_illegal'})
            continue
        original_lo, original_hi = map(float, search_box[key])
        if value < original_lo - EPS or value > original_hi + EPS:
            result['historical_outside_box'].append(key)
        low = max(original_lo, float(rule.get('minimum', original_lo)))
        high = original_hi
        step = float(steps.get(key, rule.get('step', 0)) or 0)
        if key.startswith('M_'):
            step = max(step, 1.)
        if low > high + EPS:
            result['reasons'].append({'variable': key, 'reason': 'empty_legal_intersection'})
            continue
        if step:
            first = math.ceil(low / step - EPS)
            last = math.floor(high / step + EPS)
            if first > last:
                result['reasons'].append({'variable': key, 'reason': 'no_legal_grid_point'})
                continue
            # floor(x + .5 - eps) gives a stable lower tie, including decimal .05.
            nearest = math.floor(value / step + .5 - EPS)
            target = round(min(last, max(first, nearest)) * step, 12)
            if key.startswith('M_'):
                target = int(round(target))
        else:
            target = min(high, max(low, value))
        projected[key] = target
        if abs(target - value) > EPS:
            result['changes'][key] = {'before': value, 'after': target,
                                      'delta': target - value,
                                      'distance_in_steps': abs(target - value) / step if step else None}
    if result['reasons']:
        return result
    if width_violations(projected, domain):
        result['reasons'].append({'reason': 'post_projection_width_violation'})
        return result
    result.update(accepted=True, error=None, vars=projected)
    return result
