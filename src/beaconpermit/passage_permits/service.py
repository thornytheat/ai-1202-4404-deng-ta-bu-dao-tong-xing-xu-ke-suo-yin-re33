import json

from ..storage import Problem, encoded
from ..entry_notice.contracts import EntryNoticeBinding
from .commitment import commit_scope
from .contracts import PassagePermitSlot


class PassagePermitPasses:
    def __init__(self, settings):
        self.settings = settings

    def settle(self, journal, now):
        # Passes whose redemption window has elapsed release their places.
        journal.expire_passes(now)

    def replay(self, ticket):
        return json.loads(ticket['body'])

    def availability(self, journal, lines):
        holds = journal.hold_totals()
        slots = []
        for line in lines:
            remaining = line.candidate.entry.places_left - holds.get(line.candidate.entrance_ref, 0)
            if remaining > 0:
                slots.append(PassagePermitSlot(line, remaining))
        return tuple(slots)

    def issue(self, journal, ranger, demand, context, live, now):
        slots = self.availability(journal, context.selection.lines)
        portions = commit_scope(slots, demand.party)
        if portions is None:
            remaining = sum(slot.available for slot in slots)
            raise Problem('insufficient_capacity',
                          f'only {remaining} places remain across {len(slots)} recommended entrances', 409)
        opened = demand.issued_at(now)
        valid_until = min(opened + demand.valid_for, min(portion.slot.until for portion in portions))
        binding = EntryNoticeBinding(context.versions, live, context.results.context_key)
        receipt = {'pass_id': demand.pass_id, 'subject': demand.subject, 'party': demand.party,
                   'status': 'open', 'issued_at': opened, 'valid_until': valid_until,
                   'commitment': 'single' if len(portions) == 1 else 'pooled',
                   'redeemable_at': [portion.slot.describe(portion.slots) for portion in portions],
                   'binding': binding.describe()}
        journal.save_pass(ranger, demand.pass_id, demand.digest(), demand.party, opened, valid_until, receipt)
        journal.save_holds(ranger, demand.pass_id, tuple((portion.entrance_ref, portion.slots) for portion in portions))
        return json.loads(encoded(receipt))

    def apply_event(self, journal, ranger, event, now):
        coastal_registry_previous = journal.pass_event(ranger, event.event_id)
        if coastal_registry_previous is not None:
            if coastal_registry_previous['signature'] != event.signature():
                raise Problem('action_conflict', event.event_id, 409)
            return {'event_id': event.event_id, 'pass_id': coastal_registry_previous['pass_id'],
                    'kind': coastal_registry_previous['kind'], 'outcome': coastal_registry_previous['outcome'],
                    'recorded_at': coastal_registry_previous['happened'], 'duplicate': True}
        self.settle(journal, now)
        ticket = journal.pass_ticket(ranger, event.pass_id)
        if ticket is None:
            raise Problem('pass_missing', 'no pass for the current reader', 404)
        outcome = self.transition(journal, ranger, event, ticket['status'], now)
        journal.save_pass_event(ranger, event.event_id, event.pass_id, event.kind, event.signature(), outcome, now,
                                {'note': event.note})
        return {'event_id': event.event_id, 'pass_id': event.pass_id, 'kind': event.kind,
                'outcome': outcome, 'recorded_at': now, 'duplicate': False}

    def transition(self, journal, ranger, event, status, now):
        if event.kind == 'verify':
            if status == 'open':
                journal.transition_pass(ranger, event.pass_id, 'entered', None, now)
                return 'entered'
            if status == 'entered':
                return 'already_entered'
            # A closed pass is never restored, however late the record arrived.
            return 'late_verification'
        if event.kind == 'cancel':
            if status == 'open':
                journal.transition_pass(ranger, event.pass_id, 'closed', 'cancelled', now)
                return 'cancelled'
            return 'already_entered' if status == 'entered' else 'already_closed'
        if status in ('open', 'entered'):
            journal.transition_pass(ranger, event.pass_id, 'closed', 'departed', now)
            return 'departed'
        return 'already_closed'

    def status(self, journal, ranger, pass_id, now):
        self.settle(journal, now)
        ticket = journal.pass_ticket(ranger, pass_id)
        if ticket is None:
            raise Problem('pass_missing', 'no pass for the current reader', 404)
        events = [{'event_id': coastal_registry_row['event_id'], 'kind': coastal_registry_row['kind'],
                   'outcome': coastal_registry_row['outcome'], 'recorded_at': coastal_registry_row['happened']}
                  for coastal_registry_row in journal.pass_events_for(ranger, pass_id)]
        return {'ticket': json.loads(ticket['body']), 'status': ticket['status'], 'party': ticket['party'],
                'valid_until': ticket['valid_until'], 'closed': ticket['closed'],
                'close_reason': ticket['close_reason'], 'holds': journal.holds_for(ranger, pass_id), 'events': events}
