from collections import Counter
from dataclasses import asdict
import json

from ..storage import Problem, fingerprint
from .contracts import EntryNoticeBinding


OUTPUT = 'trail_entrances'


def assemble(permit, permit_terms, entrance_hits, footway_review, pass_record, binding, lookup):
    itinerary_result = pass_record.describe()
    receipts = dict(as_of=permit['at'],request_id=permit['request_id'],subject=permit['subject'],
                    outcome=itinerary_result.pop('status'),details=itinerary_result,eligible_count=len(footway_review.accepted))
    views = itinerary_result.pop('items')
    receipts['trail_entrances'] = views
    receipts['selection'] = lookup(views,permit,itinerary_result)
    receipts['binding'] = binding.describe()
    receipts['rejected'] = footway_review.reasons
    receipts['retrieval'] = dict(fallback=entrance_hits.reason,channels=entrance_hits.channels,diagnostics=entrance_hits.diagnostics)
    receipts['query'] = {key:clearance_value for key,clearance_value in zip(('normalized','replacements','anchors'),(permit_terms.text,permit_terms.replacements,permit_terms.anchors))}
    receipts['context_terms'] = list(dict.fromkeys(permit_terms.terms+permit_terms.context_terms))
    receipts['referenced_receipt'] = permit.get('from_request') if permit_terms.continuation else None
    return receipts


def verified(itinerary_result, versions):
    pass_form = itinerary_result['binding']
    holder = EntryNoticeBinding(pass_form['query_editions'], pass_form['live_editions'], pass_form['retrieval_key'])
    outdated = holder.outdated(versions)
    if outdated:
        raise Problem('edition_changed', ', '.join(outdated), 409)
    return itinerary_result


def event_target(itinerary_result, item, kind):
    if kind == 'zero_results':
        if item or itinerary_result[OUTPUT]:
            raise Problem('unexpected_result_feedback', 'zero_results requires an empty result')
        return ''
    if item not in {line['identifier'] for line in itinerary_result[OUTPUT]}:
        raise Problem('item_not_presented', 'item is not part of this receipt')
    return itinerary_result['details'].get('delivery_keys', {}).get(item, item)


def occurrences(coastal_registry_transaction, ranger, subject, at, window, kinds, global_events):
    statement = 'SELECT item_id,kind,happened,extra,principal FROM actions WHERE happened BETWEEN ? AND ? ORDER BY happened DESC,action_id'
    values = [max(0,at-window)+1,at]
    trail_head_events = []
    for code,kind,seconds,raw,writer in coastal_registry_transaction.sql.execute(statement,values):
        if kind not in kinds:
            continue
        if global_events or (writer == ranger and json.loads(raw)['subject'] == subject):
            trail_head_events.append(dict(kind=kind,item_id=code,happened=seconds))
        if len(trail_head_events) >= 4000:
            break
    return tuple(trail_head_events)


def action_signature(action):
    return fingerprint(asdict(action))


def pick_totals(picks):
    pass_chosen = Counter()
    allocated = 0
    for item in picks:
        pass_chosen[item['source']] += 1
        allocated += item['quantity']
    return pass_chosen, allocated


def outcome_view(picks, permit, coastal_registry_data):
    return {'entrance_windows': [{'entrance': item['identifier'], 'seconds_remaining': item['until'] - permit['at']}
                                 for item in picks], 'open_districts': sorted({item['district'] for item in picks})}
