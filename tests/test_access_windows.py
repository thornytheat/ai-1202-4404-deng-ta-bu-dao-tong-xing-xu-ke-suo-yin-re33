from dataclasses import replace
import unittest

from beaconpermit.fixtures import load_scenario, load_settings
from beaconpermit.permit_publication.contracts import PermitPublicationEntry
from beaconpermit.coastal_closures.contracts import CoastalClosuresDemand
from beaconpermit.trail_names.contracts import TrailNamesInquiry
from beaconpermit.trail_names.service import token_values
from beaconpermit.gust_observations.contracts import GustObservationsFeature
from beaconpermit.entrance_lookup.contracts import EntranceLookupMatch
from beaconpermit.access_windows.contracts import AccessWindowsCandidate, AccessWindowsDecisionInput
from beaconpermit.access_windows.selection import plan


class TestDecision(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings()
        scenario = load_scenario()
        rows = scenario['catalog']['changes'][:3]
        self.candidates = tuple(AccessWindowsCandidate(PermitPublicationEntry.read(row), EntranceLookupMatch(row['identifier'],(),0.17,0.85),
                                          GustObservationsFeature(value,'live',0,None))
                                for row, value in zip(rows, (18, 32, 42)))
        first = scenario['query']
        terms = token_values('步道入场')
        self.view = AccessWindowsDecisionInput(TrailNamesInquiry('步道入场', terms, (), (), (), (), {}), CoastalClosuresDemand.read(first,'reader'),
                                  first['at'],first['limit'],first['subject'],first['request_id'],(),{})

    def decide(self, candidates=None, view=None):
        return plan(self.candidates if candidates is None else candidates, view or self.view, self.settings)

    def test_empty_candidates_have_typed_reason(self):
        self.assertEqual(self.decide(()).reasons, {'no_candidates':1})

    def test_online_business_outcome_from_measured_inputs(self):
        result = self.decide()
        self.assertEqual(result.status, 'entrances_open')
        self.assertTrue(result.lines)
        supplied = {item.entrance_ref:item.entry.places_left for item in self.candidates}
        self.assertTrue(all(0 < item.quantity <= supplied[item.candidate.entrance_ref] for item in result.lines))

    def test_optional_order_is_deterministic(self):
        result = self.decide()
        backwards = self.decide(tuple(reversed(self.candidates)))
        self.assertEqual(backwards, result)

    def test_display_budget_caps_recommendations(self):
        result = self.decide(view=replace(self.view,limit=1))
        self.assertLessEqual(len(result.lines),1)

    def test_domain_edge_changes_actual_recommendation(self):
        winds = tuple(replace(item,feature=replace(item.feature,value=70)) for item in self.candidates)
        opened = self.decide(winds)
        self.assertEqual([line.candidate.entrance_ref for line in opened.lines],[self.candidates[2].entrance_ref])
        self.assertEqual(opened.reasons['wind_or_limited_time'],2)

    def test_explanation_tracks_the_returned_items(self):
        result = self.decide()
        documents = result.describe()['items']
        observed = {item.entrance_ref:item.feature.value for item in self.candidates}
        for item in documents:
            self.assertEqual(item['signals']['value'], observed[item['identifier']])
            self.assertTrue(item['reason'])
