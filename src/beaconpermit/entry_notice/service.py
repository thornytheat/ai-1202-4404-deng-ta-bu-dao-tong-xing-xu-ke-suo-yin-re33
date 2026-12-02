import json

from ..storage import Problem, encoded, fingerprint
from .audit import action_signature, assemble, event_target, occurrences, outcome_view, verified
from .contracts import EntryNoticeAction


class EntryNoticeReceipts:
    def __init__(self, settings):
        self.settings = settings

    def request_key(self, permit):
        # An omitted time stays absent from the retry signature.
        return fingerprint(permit)

    def cached(self, coastal_registry_transaction, ranger, request_id, digest, editions):
        coastal_registry_previous = coastal_registry_transaction.receipt(ranger, request_id)
        if coastal_registry_previous is None:
            return None
        token, itinerary_result = coastal_registry_previous
        if digest != token:
            raise Problem('request_conflict', 'same request_id with different parameters', 409)
        return verified(itinerary_result, editions)

    def retrieve(self, coastal_registry_transaction, ranger, request_id, editions):
        stored = coastal_registry_transaction.receipt(ranger, request_id)
        if stored is None:
            raise Problem('receipt_missing', 'no receipt for the current reader', 404)
        return verified(stored[1], editions)

    def write(self, coastal_registry_transaction, ranger, permit, digest, permit_terms, entrance_hits, footway_review, pass_record, binding):
        itinerary_result = assemble(permit, permit_terms, entrance_hits, footway_review, pass_record, binding, outcome_view)
        coastal_registry_transaction.save_receipt(ranger, permit['request_id'], digest, itinerary_result)
        return json.loads(encoded(itinerary_result))

    def recheck(self, coastal_registry_transaction, itinerary_result, ranger, now, coastal_registry, footway_constraints):
        saved = {line['identifier'] for line in itinerary_result['trail_entrances']}
        if not saved:
            return itinerary_result
        generation = itinerary_result['binding']['query_editions']['catalog']['generation']
        published, current_entries = coastal_registry.at(coastal_registry_transaction, now)
        if generation != published['generation'] and not self.settings['citations']:
            current_entries = coastal_registry.at(coastal_registry_transaction, itinerary_result['as_of'])[1]
        targets = tuple(entrance for entrance in current_entries if entrance.entrance_ref in saved)
        access_note_permitted = footway_constraints.covers(coastal_registry_transaction, ranger, targets, now)
        if saved != access_note_permitted:
            raise Problem('eligibility_changed', 'cited or selected entries are no longer available', 409)
        return itinerary_result

    def history(self, coastal_registry_transaction, ranger, subject, at):
        return occurrences(coastal_registry_transaction, ranger, subject, at, self.settings['event_horizon'], self.settings['actions'],
                           self.settings['shared_history'])

    def feedback(self, coastal_registry_transaction, ranger, raw, time, editions, recheck):
        action = EntryNoticeAction.read(raw)
        if self.settings['shared_history'] and ranger not in self.settings['feedback_authorities']:
            raise Problem('feedback_authority_required', 'shared attendance requires staff', 403)
        if action.kind not in self.settings['actions']:
            raise Problem('unknown_feedback', action.kind)
        signature = action_signature(action)
        coastal_registry_previous = coastal_registry_transaction.action(ranger, action.action_id)
        if coastal_registry_previous is not None:
            if json.loads(coastal_registry_previous['extra'])['signature'] != signature:
                raise Problem('action_conflict', action.action_id, 409)
            return {'action_id': action.action_id, 'recorded_at': coastal_registry_previous['happened'], 'duplicate': True}
        answer = recheck(self.retrieve(coastal_registry_transaction, ranger, action.request_id, editions))
        if time < answer['as_of']:
            raise Problem('early_feedback', 'feedback cannot precede the decision')
        access_note_target = event_target(answer, action.item_id, action.kind)
        routing = answer['details'].get('routing', {})
        coastal_registry_transaction.save_action(ranger, action.action_id, action.request_id, access_note_target, action.kind, time,
                       {'signature': signature, 'subject': answer['subject'], 'note': action.note,
                        'variant': routing.get('variant'), 'experiment': routing.get('name')})
        return {'action_id': action.action_id, 'recorded_at': time, 'duplicate': False}
