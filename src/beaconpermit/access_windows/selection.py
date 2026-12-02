from collections import Counter
from dataclasses import replace
from itertools import groupby
from math import log1p

from .contracts import AccessWindowsDecision, AccessWindowsLine


def ordered(entrance_candidates, penalty):
    return sorted(entrance_candidates, key=lambda item: (*penalty(item), -item.match.relevance, item.entrance_ref))


def allocate(entrance_candidates, limit, amount, reason):
    remaining = amount
    accepted = []
    for entrance_candidate in entrance_candidates:
        allocated = min(remaining, entrance_candidate.entry.places_left)
        if allocated > 0:
            accepted.append(AccessWindowsLine(entrance_candidate, allocated, reason))
            remaining -= allocated
        if remaining == 0 or len(accepted) == limit:
            break
    return tuple(accepted), remaining


def placed(route_records, limit, quantity, why):
    return tuple(AccessWindowsLine(item, quantity, why) for item in route_records[:limit])


def diversify(route_records, limit, per_group, attribute, penalty):
    remaining = list(route_records)
    used = Counter()
    pass_issued = []
    while remaining and len(pass_issued) < limit:
        valid = [item for item in remaining if used[getattr(item.entry, attribute)] < per_group]
        if not valid:
            break
        choice = min(valid, key=lambda c: (*penalty(c, used[getattr(c.entry, attribute)]),
                                           -c.match.relevance, c.entrance_ref))
        used[getattr(choice.entry, attribute)] += 1
        remaining.remove(choice)
        pass_issued.append(choice)
    return pass_issued, dict(used)


def plan(entrance_candidates, view, settings):
    if not entrance_candidates:
        return AccessWindowsDecision(reasons={'no_candidates': 1})
    return decide(entrance_candidates, view, settings)


def decide(entrance_candidates, view, settings):
    def safe(item):
        return item.feature.value < settings['gust_limit'] or 'sheltered' in item.entry.inspection_markers

    admitted = [item for item in entrance_candidates if safe(item) and item.entry.entry_until - view.at >= settings['minimum_visit']]
    itinerary = ordered(admitted, lambda item: (item.feature.value, -(item.entry.entry_until - view.at)))
    leaves = placed(itinerary, view.limit, view.demand.amount, 'coastal_window_available')
    return AccessWindowsDecision(leaves, 'entrances_open' if leaves else 'entry_suspended',
                    reasons={'wind_or_limited_time': len(entrance_candidates) - len(admitted)})


def explain(plan, entrance_candidates, view):
    sheltered = [line.candidate.entrance_ref for line in plan.lines if 'sheltered' in line.candidate.entry.inspection_markers]
    book = sorted((round(gate.feature.value,2),gate.entrance_ref) for gate in entrance_candidates)
    return {'sheltered_entrances':sheltered,'recorded_gust_kmh':{entrance_ref: gust for gust,entrance_ref in book},
            'required_visit_party':view.demand.amount}
