from math import isfinite

from ..storage import Problem
from .contracts import AccessWindowsCandidate, AccessWindowsDecisionInput
from .selection import explain, plan


class AccessWindowsDeskDecision:
    def __init__(self, settings):
        self.settings = settings

    def choose(self, entrance_entries, entrance_hits, clearance_signals, inquiry, permit_demand, permit, at, trail_head_events, control=None):
        by_identifier = {entrance.entrance_ref: entrance for entrance in entrance_entries}
        entrance_candidates = []
        for match in entrance_hits:
            item = by_identifier.get(match.entrance_ref)
            clearance_feature = clearance_signals.get(match.entrance_ref)
            if item is None or clearance_feature is None:
                raise Problem('candidate_context_changed', 'inconsistent catalog, retrieval or feature input', 409)
            entrance_candidates.append(AccessWindowsCandidate(item, match, clearance_feature))
        environment = AccessWindowsDecisionInput(inquiry, permit_demand, at, permit['limit'], permit['subject'],
                                    permit['request_id'], tuple(trail_head_events), control or {})
        pass_selection = plan(tuple(entrance_candidates), environment, self.settings)
        self.validate(pass_selection, by_identifier, environment)
        pass_selection.details['allocation_notes'] = explain(pass_selection, entrance_candidates, environment)
        return pass_selection

    def validate(self, plan_result, indexed, permit):
        line_refs = [line.candidate.entrance_ref for line in plan_result.lines]
        if len(line_refs) > permit.limit or len(line_refs) > len(set(line_refs)):
            raise Problem('invalid_selection_count','invalid or repeated line count',409)
        limit = permit.demand.amount if self.settings.get('collective_amount') else sum(indexed[key].places_left for key in line_refs)
        for itinerary_result in plan_result.lines:
            if itinerary_result.quantity <= 0 or itinerary_result.quantity > indexed[itinerary_result.candidate.entrance_ref].places_left:
                raise Problem('invalid_selection_quantity','supply is outside catalog bounds',409)
            if not isfinite(itinerary_result.candidate.feature.value):
                raise Problem('invalid_selection_quantity','invalid feature',409)
            limit -= itinerary_result.quantity
        if limit < 0:
            raise Problem('invalid_selection_quantity','inventory allocation above demand',409)
        self.verify_evidence(plan_result,indexed)

    def verify_evidence(self, plan_result, indexed):
        identifiers = [line.candidate.entrance_ref for line in plan_result.lines]
        if not self.settings['citations']:
            return
        source_ids = []
        for span in plan_result.details.get('citations', ()):
            entrance_ref = span['identifier']
            entrance = indexed.get(entrance_ref)
            if entrance is None or entrance.safety_instructions[span['start']:span['end']] != span['quote']:
                raise Problem('citation_changed', 'citation no longer maps to its exact source', 409)
            source_ids.append(entrance_ref)
        if source_ids != identifiers:
            raise Problem('citation_missing', 'every answer must have the matching source span', 409)
