from collections import Counter, defaultdict

from ..trail_names.contracts import fold


def active_policy(gates, at, ranger):
    suspended = defaultdict(list)
    audience = {'public'}
    for gate in gates:
        if not gate.entry_from <= at < gate.entry_until:
            continue
        if gate.kind == 'allow':
            ranger_principal, role = gate.subject.split(':', 1)
            if ranger_principal == ranger:
                audience.add(role)
        else:
            suspended[(gate.selector, gate.subject)].append(gate.reason)
    return audience, suspended


def blocked(entrance, policies):
    # Item-level documentation wins over location-wide restrictions in explanations.
    for entrance_name in ('identifier', 'source', 'district', 'category'):
        entrance_hits = policies.get((entrance_name, getattr(entrance, {'identifier': 'entrance_ref', 'district': 'ranger_zone', 'category': 'entrance_class'}.get(entrance_name, entrance_name))))
        if entrance_hits:
            return sorted(entrance_hits)[0]
    return None


def prefilter(entrance_entries, gates, permit_terms, permit_demand, at, settings):
    public, footway_constraints = active_policy(gates, at, permit_demand.actor)
    passed = []
    reasons = Counter()
    for entrance in entrance_entries:
        if not public.intersection(entrance.permitted_groups):
            continue
        reason = blocked(entrance, footway_constraints) or structural_reason(entrance, permit_demand, permit_terms, at)
        reason = reason or domain_reason(entrance, permit_demand, settings)
        if reason:
            reasons[reason] += 1
        else:
            passed.append(entrance)
    return tuple(passed), dict(sorted(reasons.items()))


def structural_reason(entrance, permit_demand, permit_terms, at):
    if not entrance.entry_from <= at < entrance.entry_until:
        return 'window_closed'
    if permit_demand.ranger_zone and entrance.ranger_zone != permit_demand.ranger_zone:
        return 'district_mismatch'
    if permit_demand.entrance_class and entrance.entrance_class != permit_demand.entrance_class:
        return 'category_mismatch'
    if entrance.places_left <= 0:
        return 'no_capacity'
    source = fold(' '.join((entrance.entrance_ref, entrance.trail_notice, entrance.safety_instructions, *entrance.trail_markers)))
    if permit_terms.anchors and not all(anchor in source for anchor in permit_terms.anchors):
        return 'wrong_model'
    if any(term in source for term in permit_terms.excluded):
        return 'excluded_phrase'
    return None


def domain_reason(entrance, permit_demand, settings):
    if 'ranger_inspection' in entrance.inspection_markers:
        return 'under_coastal_inspection'
    if permit_demand.permitted_wind_grade is not None and entrance.permitted_wind_grade < permit_demand.permitted_wind_grade:
        return 'exceeds_wind_grade'
    if entrance.places_left < permit_demand.amount:
        return 'group_needs_more_places'
    return None
