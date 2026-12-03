from dataclasses import dataclass, replace
from time import time

from .storage import PermitLedger, Problem, as_object, fingerprint, key, number, whole
from .trail_names.service import TrailNamesRewriter
from .permit_publication.service import PermitPublicationCatalog
from .coastal_closures.contracts import CoastalClosuresDemand
from .coastal_closures.service import CoastalClosuresRestrictions
from .entrance_lookup.service import EntranceLookupFinder
from .gust_observations.service import GustObservationsObservations, freshness, selection_counts
from .access_windows.service import AccessWindowsDeskDecision
from .entry_notice.contracts import EntryNoticeBinding
from .entry_notice.service import EntryNoticeReceipts
from .passage_permits.contracts import PassagePermitDemand, PassagePermitEvent
from .passage_permits.service import PassagePermitPasses


@dataclass(frozen=True)
class PipelineContext:
    terms: object
    results: object
    clearance: object
    selection: object
    versions: dict


class PermitDesk:
    def __init__(self, path, settings, clock=None):
        self.clock = clock or (lambda: int(time()))
        self.settings = settings
        self.ledger = PermitLedger(path)
        self.rewrite = TrailNamesRewriter()
        self.catalog = PermitPublicationCatalog()
        self.policies = CoastalClosuresRestrictions(settings)
        self.finder = EntranceLookupFinder(settings)
        self.features = GustObservationsObservations(settings)
        self.decider = AccessWindowsDeskDecision(settings)
        self.receipts = EntryNoticeReceipts(settings)
        self.passage = PassagePermitPasses(settings)
        self.experiments = None
        self.commands = {'stage': self.catalog.stage, 'publish': self.catalog.publish, 'restore': self.catalog.restore,
                         'lexicon': self.rewrite.update, 'restrictions': self.policies.update,
                         'observations': self.features.append}
        self.streams = ['catalog', 'lexicon', 'restrictions', 'observations']
        if self.experiments is not None:
            self.streams.append('experiments')
            self.commands['experiment'] = self.experiments.update

    def manage(self, action, pass_form):
        footway_endpoint = self.commands.get(action)
        if footway_endpoint is None:
            raise Problem('operation_missing', action, 404)
        with self.ledger.transaction(writing=True) as coastal_registry_transaction:
            return footway_endpoint(coastal_registry_transaction, as_object(pass_form, 'administrative document'))

    def editions(self):
        with self.ledger.transaction() as coastal_registry_transaction:
            now = self.clock()
            return {entrance_name: {'active': coastal_registry_transaction.edition(entrance_name, at=now).marker, 'head': coastal_registry_transaction.edition(entrance_name).marker}
                    for entrance_name in self.streams}

    def _live(self, coastal_registry_transaction, now):
        live = {entrance_name: coastal_registry_transaction.edition(entrance_name, at=now).marker for entrance_name in self.streams}
        return live | {'settings': fingerprint(self.settings)}

    def _request(self, pass_form, now):
        coastal_registry_data = as_object(pass_form, 'query')
        access_note_permitted = {'text', 'scope', 'request_id', 'subject', 'at', 'amount', 'limit', 'district', 'category',
                   'wind_grade', 'from_request', 'experiment'}
        unknown = sorted(coastal_registry_data.keys() - access_note_permitted)
        if unknown:
            raise Problem('unrecognized_query_field', ', '.join(unknown))
        itinerary_result = {entrance_name: key(coastal_registry_data[entrance_name], entrance_name) for entrance_name in ('scope', 'district', 'category', 'from_request', 'experiment') if entrance_name in coastal_registry_data}
        itinerary_result['request_id'] = key(coastal_registry_data.get('request_id'), 'request_id')
        itinerary_result['subject'] = key(coastal_registry_data.get('subject', itinerary_result['request_id']), 'subject')
        itinerary_result['text'] = key(coastal_registry_data.get('text'), 'text', 420)
        itinerary_result['limit'] = whole(coastal_registry_data.get('limit', 4), 'limit', 1, self.settings['display_limit'])
        itinerary_result['amount'] = whole(coastal_registry_data.get('amount', 1), 'amount', 1, self.settings['max_request'])
        if 'wind_grade' in coastal_registry_data:
            itinerary_result['wind_grade'] = number(coastal_registry_data['wind_grade'], 'wind_grade')
        if 'at' in coastal_registry_data:
            itinerary_result['at'] = whole(coastal_registry_data['at'], 'at', high=now)
        return itinerary_result

    def search(self, pass_form, ranger):
        ranger = key(ranger, 'actor')
        with self.ledger.transaction(writing=True) as coastal_registry_transaction:
            now = self.clock()
            permit = self._request(pass_form, now)
            digest = self.receipts.request_key(permit)
            permit.setdefault('at', now)
            live = self._live(coastal_registry_transaction, now)
            existing = self.receipts.cached(coastal_registry_transaction, ranger, permit['request_id'], digest, live)
            if existing is not None:
                return self.receipts.recheck(coastal_registry_transaction, existing, ranger, now, self.catalog, self.policies)
            return self.execute(coastal_registry_transaction, ranger, permit, now, live, digest)

    def candidates_at(self, coastal_registry_transaction, permit_demand, as_of, now):
        coastal_registry_version, entrance_entries = self.catalog.at(coastal_registry_transaction, as_of)
        if as_of != now:
            # Grant history is usable only when the principal still has access.
            permitted = self.policies.covers(coastal_registry_transaction, permit_demand.actor, entrance_entries, now)
            entrance_entries = tuple(item for item in entrance_entries if item.entrance_ref in permitted)
            if self.settings['citations']:
                tide_current = {item.entrance_ref: item for item in self.catalog.at(coastal_registry_transaction, now)[1]}
                entrance_entries = tuple(item for item in entrance_entries if tide_current.get(item.entrance_ref) == item)
        return coastal_registry_version, entrance_entries

    def execute(self, journal, ranger_principal, permit, seen, live, digest):
        context = self.pipeline(journal, ranger_principal, permit, seen, live)
        binding = EntryNoticeBinding(context.versions, live, context.results.context_key)
        return self.receipts.write(journal, ranger_principal, permit, digest, context.terms, context.results,
                                   context.clearance, context.selection, binding)

    def pipeline(self, journal, ranger_principal, permit, seen, live):
        # One SQL snapshot covers every work stage, including the receipt at the end.
        instant = permit['at']
        actor_request = CoastalClosuresDemand.read(permit,ranger_principal)
        published, entrance_entries = self.candidates_at(journal, actor_request, instant, seen)
        memory = self.previous_turn(journal, ranger_principal, permit, seen, live)
        permit_terms = self.rewrite.prepare(journal,permit,instant,memory)
        clearance = self.policies.apply(journal,entrance_entries,permit_terms,actor_request,instant)
        versions = dict(zip(('catalog','lexicon','restrictions'),(published,permit_terms.edition,clearance.edition)))
        results = self.finder.search(permit_terms,clearance.accepted,versions)
        relevant = {card.entrance_ref for card in results.matches}
        entrance_candidates = tuple(filter(lambda item: item.entrance_ref in relevant,clearance.accepted))
        clearance_signals, feature_map = self.features.at(journal,entrance_candidates,instant)
        versions.update(observations=clearance_signals)
        pass_selection = self.decide_live(journal, actor_request, permit, live, versions, seen, permit_terms, results, entrance_candidates, feature_map)
        return PipelineContext(permit_terms, results, clearance, pass_selection, versions)

    def issue_pass(self, ranger, pass_form):
        ranger = key(ranger, 'actor')
        with self.ledger.transaction(writing=True) as coastal_registry_transaction:
            now = self.clock()
            demand = PassagePermitDemand.read(pass_form, self.settings, now)
            existing = coastal_registry_transaction.pass_ticket(ranger, demand.pass_id)
            if existing is not None:
                if existing['request_digest'] != demand.digest():
                    raise Problem('request_conflict', 'same pass_id with different parameters', 409)
                return self.passage.replay(existing)
            self.passage.settle(coastal_registry_transaction, now)
            live = self._live(coastal_registry_transaction, now)
            context = self.pipeline(coastal_registry_transaction, ranger, demand.permit(now), now, live)
            return self.passage.issue(coastal_registry_transaction, ranger, demand, context, live, now)

    def pass_event(self, ranger, pass_form):
        ranger = key(ranger, 'actor')
        with self.ledger.transaction(writing=True) as coastal_registry_transaction:
            return self.passage.apply_event(coastal_registry_transaction, ranger, PassagePermitEvent.read(pass_form), self.clock())

    def pass_status(self, ranger, pass_id):
        ranger = key(ranger, 'actor')
        with self.ledger.transaction(writing=True) as coastal_registry_transaction:
            return self.passage.status(coastal_registry_transaction, ranger, key(pass_id, 'pass_id'), self.clock())


    def previous_turn(self, journal, reader, permit, now, versions):
        entrance_ref = permit.get('from_request')
        if entrance_ref is None:
            return ()
        cached = self.receipts.retrieve(journal,reader,entrance_ref,versions)
        checked = self.receipts.recheck(journal,cached,reader,now,self.catalog,self.policies)
        if checked['as_of'] > permit['at'] or checked['subject'] != permit['subject']:
            raise Problem('invalid_conversation','previous turn must refer to same earlier subject',409)
        return checked['context_terms']

    def decide_live(self, coastal_registry_transaction, permit_demand, permit, live, revisions, now, words, recall, entrance_entries, values):
        when = permit['at']
        trail_head_events = self.receipts.history(coastal_registry_transaction, permit_demand.actor, permit['subject'], when)
        trial = self.experiments
        control = trial.assignment(coastal_registry_transaction, permit, permit_demand, when, now) if trial else None
        picked = self.decider.choose(entrance_entries,recall.matches,values,words,permit_demand,permit,when,trail_head_events,control)
        if trial and picked.lines:
            revisions['experiments'] = live['experiments']
            trial.log_display(coastal_registry_transaction,control,picked.details['routing'],now)
        picked.details['signal_summary'] = selection_counts(values)
        picked.details['signal_freshness'] = freshness(values,self.settings['feature_ttl'])
        return picked

    def receipt(self, ranger, request_id):
        with self.ledger.transaction() as coastal_registry_transaction:
            now = self.clock()
            itinerary_result = self.receipts.retrieve(coastal_registry_transaction, ranger, key(request_id, 'request_id'), self._live(coastal_registry_transaction, now))
            return self.receipts.recheck(coastal_registry_transaction, itinerary_result, ranger, now, self.catalog, self.policies)

    def feedback(self, ranger, pass_form):
        with self.ledger.transaction(writing=True) as coastal_registry_transaction:
            now = self.clock()
            return self.receipts.feedback(coastal_registry_transaction, ranger, pass_form, now, self._live(coastal_registry_transaction, now),
                                          lambda itinerary_result: self.receipts.recheck(coastal_registry_transaction, itinerary_result, ranger, now, self.catalog, self.policies))
