from collections import Counter, defaultdict
from dataclasses import asdict

from ..storage import Problem, many
from .contracts import CURRENT, LEGACY, GustObservationsFeature, GustObservationsObservation


def reconcile(existing, supplied):
    catalogue = {}
    historical = {}
    broken = set()
    pass_rejects = {}
    positions = defaultdict(list)
    for content in existing:
        clearance_sample = GustObservationsObservation(**content)
        historical[clearance_sample.unique_key] = clearance_sample
    for line, content in enumerate(many(supplied, 'rows'), 1):
        try:
            item = GustObservationsObservation.read(content)
        except Problem as error:
            pass_rejects[line] = error.code
            continue
        entrance_ref = item.unique_key
        positions[entrance_ref].append(line)
        original = historical.get(entrance_ref, catalogue.get(entrance_ref))
        if original is None:
            catalogue[entrance_ref] = item
        elif original != item:
            broken.add(entrance_ref)
    reject = {position:'conflicting_observation' for code in broken for position in positions[code]}
    for entrance_ref in broken:
        catalogue.pop(entrance_ref, None)
    complete = historical | catalogue
    return [asdict(complete[identity]) for identity in sorted(complete)], [
        {'row':num,'reason':msg} for num,msg in sorted((reject|pass_rejects).items())]


def normalized(coastal_registry_row, settings):
    if coastal_registry_row.schema == 2 and coastal_registry_row.unit == CURRENT:
        clearance_value = coastal_registry_row.value
    elif coastal_registry_row.schema == 1 and coastal_registry_row.unit == LEGACY:
        clearance_value = coastal_registry_row.value * settings['legacy_factor']
    else:
        return None
    if not 0 <= clearance_value <= settings['signal_max']:
        return None
    return round(clearance_value, 8)


def select(coastal_registry_history, at, clearance_baseline, settings):
    published = tuple(filter(lambda coastal_registry_row: coastal_registry_row.received <= at and coastal_registry_row.sampled <= at, coastal_registry_history))
    boundary = at - settings['feature_ttl']
    if all(item.sampled <= boundary for item in published):
        reason = 'expired_observation' if published else 'no_observation_as_of'
        return GustObservationsFeature(clearance_baseline, 'baseline', None, reason)
    distribution = [(item, normalized(item,settings)) for item in published if item.sampled > boundary]
    valid = [(item, float(estimate)) for item, estimate in distribution if estimate is not None]
    if valid:
        return live_feature(valid,at,settings)
    return GustObservationsFeature(clearance_baseline,'baseline',None,'incompatible_schema')


def live_feature(usable, at, settings):
    from math import exp2, fsum

    distinct = {}
    for coastal_registry_row, clearance_value in sorted(usable, key=lambda item: (item[0].sampled, item[0].received, item[0].schema, item[0].origin)):
        distinct[coastal_registry_row.sampled] = (coastal_registry_row, clearance_value)
    pass_issued = [distinct[sample] for sample in sorted(distinct, reverse=True)[:3]]
    newest = pass_issued[0][0].sampled
    weighted = [exp2(-(newest - coastal_registry_row.sampled) / settings['half_life']) for coastal_registry_row, _ in pass_issued]
    aggregate = fsum(clearance_value * weight for (_, clearance_value), weight in zip(pass_issued, weighted)) / fsum(weighted)
    return GustObservationsFeature(round(aggregate, 8), 'weighted', at - newest, None,
                   tuple((coastal_registry_row.origin, coastal_registry_row.sampled) for coastal_registry_row, _ in pass_issued))


def partition_observations(coastal_registry_version, requested):
    """Bridge one edition to the current possible items and drop all unrelated histories."""
    entrance_candidates = {entrance.entrance_ref: [] for entrance in requested}
    for snapshot in coastal_registry_version.value or ():
        entrance_ref = snapshot['entrance_ref']
        if entrance_ref in entrance_candidates:
            entrance_candidates[entrance_ref].append(GustObservationsObservation(**snapshot))
    return entrance_candidates


def selection_counts(clearance_signals):
    active = {key: clearance_feature for key, clearance_feature in clearance_signals.items() if clearance_feature.reason is None}
    unavailable = [key for key in sorted(clearance_signals) if key not in active]
    report = {'awaiting_wind_meter': unavailable}
    report['measured_gust_kmh'] = max((item.value for item in active.values()),default=None)
    report['source_sample_counts'] = {
        key: len(clearance_feature.observations) for key,clearance_feature in active.items()
    }
    caution = [entrance_ref for entrance_ref,clearance_value in sorted(clearance_signals.items()) if clearance_value.value>=35]
    report['requires_wind_check'] = caution
    strongest = max(active.values(),key=lambda clearance_value:clearance_value.value,default=None)
    if strongest:
        report['peak_report_age_seconds'] = strongest.age
        report['wind_meter_origins'] = sorted({origin for origin,_ in strongest.observations})
    else:
        report['wind_meter_origins'] = []
    return report


def freshness(clearance_signals, horizon):
    updated = []
    near_expiry = []
    unsampled = []
    for reference, measurement in sorted(clearance_signals.items()):
        if measurement.age is None:
            unsampled.append(reference)
            continue
        if measurement.age * 2 >= horizon:
            near_expiry.append(reference)
        else:
            updated.append(reference)
    return {'within_half_ttl': updated, 'older_readings': near_expiry, 'baseline_only': unsampled}
