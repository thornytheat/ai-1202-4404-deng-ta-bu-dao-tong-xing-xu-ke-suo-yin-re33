from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import unittest

from beaconpermit.desk import PermitDesk
from beaconpermit.fixtures import load_scenario, load_settings, stage_initial
from beaconpermit.server import ROOT_ROUTE, Service
from beaconpermit.storage import Problem


CAPACITY = {'permit-north': 5, 'permit-central': 7, 'permit-west': 5, 'permit-training': 2}


@contextmanager
def running(desk):
    with Service(('127.0.0.1', 0), desk, 'terminal-operator', {'staff': 'staff-roster-demo'}) as service:
        thread = Thread(target=service.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        try:
            yield 'http://127.0.0.1:' + str(service.server_port)
        finally:
            service.shutdown()
            thread.join(timeout=2)


def ask(site, route, body=None, token=None):
    headers = {'Content-Type': 'application/json'}
    if token is not None:
        headers['Authorization'] = 'Bearer ' + token
    request = Request(site + route, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    try:
        with urlopen(request, timeout=5) as result:
            return result.status, json.load(result)
    except HTTPError as error:
        with error:
            return error.code, json.load(error)


class TestPassagePermits(unittest.TestCase):
    def setUp(self):
        self.sample = load_scenario()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = self.sample['query']['at']
        self.desk = PermitDesk(Path(temp.name) / 'live.sqlite3', load_settings(), lambda: self.now)
        self.assertTrue(stage_initial(self.desk, self.sample))

    def issue(self, pass_id, party, **extra):
        form = {'pass_id': pass_id, 'subject': f'team-{pass_id}', 'text': '栈道通行',
                'party': party, 'valid_for': 600, 'wind_grade': 4.0}
        form.update(extra)
        return self.desk.issue_pass('reader', form)

    def event(self, event_id, pass_id, kind):
        return self.desk.pass_event('reader', {'event_id': event_id, 'pass_id': pass_id, 'kind': kind})

    def holds(self):
        with self.desk.ledger.transaction() as coastal_registry_transaction:
            return coastal_registry_transaction.hold_totals()

    def assert_within_capacity(self):
        holds = self.holds()
        for entrance, slots in holds.items():
            self.assertLessEqual(slots, CAPACITY[entrance])
        return holds

    def strong_wind(self):
        rows = [{'identifier': ref, 'field': 'gust_kmh', 'sampled': 1780000350, 'received': 1780000355,
                 'schema': 2, 'unit': 'km/h', 'value': value, 'origin': 'registered'}
                for ref, value in (('permit-north', 70.0), ('permit-central', 68.0), ('permit-west', 62.0))]
        report = self.desk.manage('observations', {'expected_generation': 1, 'effective_at': 1780000360, 'rows': rows})
        self.assertEqual(report['rejected'], [])

    def test_strong_wind_commits_only_sheltered_entrances_with_places(self):
        self.strong_wind()
        receipt = self.issue('pass-wind', 3)
        self.assertEqual(receipt['commitment'], 'single')
        self.assertEqual([line['entrance'] for line in receipt['redeemable_at']], ['permit-west'])
        self.assertTrue(receipt['redeemable_at'][0]['sheltered'])
        self.assertEqual(receipt['redeemable_at'][0]['slots'], 3)
        self.assertEqual(self.holds(), {'permit-west': 3})
        self.issue('pass-wind-2', 2)
        with self.assertRaises(Problem) as failure:
            self.issue('pass-wind-3', 1)
        self.assertEqual(failure.exception.code, 'insufficient_capacity')
        self.assert_within_capacity()

    def test_pooled_commitment_when_no_single_entrance_fits(self):
        with self.assertRaises(Problem) as failure:
            self.issue('pass-huge', 18)
        self.assertEqual(failure.exception.code, 'insufficient_capacity')
        receipt = self.issue('pass-big', 13)
        self.assertEqual(receipt['commitment'], 'pooled')
        self.assertEqual([(line['entrance'], line['slots']) for line in receipt['redeemable_at']],
                         [('permit-north', 5), ('permit-central', 7), ('permit-west', 1)])
        self.assertEqual(receipt['party'], 13)
        self.assertEqual(receipt['valid_until'], self.now + 600)
        self.assertEqual(self.holds(), {'permit-north': 5, 'permit-central': 7, 'permit-west': 1})
        self.assert_within_capacity()

    def test_same_pass_retry_does_not_deduct_twice(self):
        first = self.issue('pass-1', 2)
        self.assertEqual(self.issue('pass-1', 2), first)
        self.assertEqual(self.holds(), {'permit-north': 2})
        with self.assertRaises(Problem) as failure:
            self.issue('pass-1', 3)
        self.assertEqual(failure.exception.code, 'request_conflict')
        self.assertEqual(self.holds(), {'permit-north': 2})
        with self.desk.ledger.transaction() as coastal_registry_transaction:
            self.assertEqual(coastal_registry_transaction.sql.execute('SELECT COUNT(*) FROM passes').fetchone()[0], 1)
        with ThreadPoolExecutor(max_workers=4) as pool:
            replies = list(pool.map(lambda _: self.issue('pass-2', 2), range(4)))
        self.assertTrue(all(reply == replies[0] for reply in replies))
        self.assertEqual(self.holds(), {'permit-north': 4})

    def test_simultaneous_teams_never_exceed_capacity(self):
        def work(index):
            try:
                return self.issue(f'pass-{index}', 2)
            except Problem as error:
                return error
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(work, range(10)))
        issued = [result for result in results if not isinstance(result, Problem)]
        rejected = [result for result in results if isinstance(result, Problem)]
        self.assertEqual(len(issued), 8)
        self.assertTrue(all(error.code == 'insufficient_capacity' for error in rejected))
        self.assertEqual(sum(self.assert_within_capacity().values()), 16)

    def test_cancel_and_departure_release_slots_for_reissue(self):
        self.issue('pass-a', 5)
        self.issue('pass-b', 7)
        self.issue('pass-c', 5)
        with self.assertRaises(Problem) as failure:
            self.issue('pass-d', 1)
        self.assertEqual(failure.exception.code, 'insufficient_capacity')
        self.assertEqual(self.event('ev-1', 'pass-b', 'cancel')['outcome'], 'cancelled')
        self.assertEqual(self.holds(), {'permit-north': 5, 'permit-west': 5})
        receipt = self.issue('pass-d', 1)
        self.assertEqual([line['entrance'] for line in receipt['redeemable_at']], ['permit-central'])
        self.assertEqual(self.event('ev-2', 'pass-d', 'verify')['outcome'], 'entered')
        self.assertEqual(self.holds()['permit-central'], 1)
        self.assertEqual(self.event('ev-3', 'pass-d', 'depart')['outcome'], 'departed')
        self.assertNotIn('permit-central', self.holds())
        receipt = self.issue('pass-e', 7)
        self.assertEqual([line['entrance'] for line in receipt['redeemable_at']], ['permit-central'])
        self.assert_within_capacity()

    def test_late_verification_never_restores_a_closed_pass(self):
        self.issue('pass-x', 2, valid_for=100)
        self.assertEqual(self.event('ev-c', 'pass-x', 'cancel')['outcome'], 'cancelled')
        self.assertEqual(self.event('ev-v', 'pass-x', 'verify')['outcome'], 'late_verification')
        view = self.desk.pass_status('reader', 'pass-x')
        self.assertEqual(view['status'], 'closed')
        self.assertEqual(view['close_reason'], 'cancelled')
        self.assertEqual(view['holds'], {})
        again = self.event('ev-v', 'pass-x', 'verify')
        self.assertEqual(again['outcome'], 'late_verification')
        self.assertTrue(again['duplicate'])
        self.assertEqual(self.holds(), {})
        receipt = self.issue('pass-y', 2)
        self.assertEqual([line['entrance'] for line in receipt['redeemable_at']], ['permit-north'])
        self.assertEqual(self.holds(), {'permit-north': 2})
        with self.assertRaises(Problem) as failure:
            self.desk.pass_event('reader', {'event_id': 'ev-v', 'pass_id': 'pass-y', 'kind': 'verify'})
        self.assertEqual(failure.exception.code, 'action_conflict')

    def test_expired_pass_releases_slots_and_late_verify_is_rejected(self):
        self.issue('pass-e', 2, valid_for=100)
        self.now += 200
        self.assertEqual(self.event('ev-late', 'pass-e', 'verify')['outcome'], 'late_verification')
        view = self.desk.pass_status('reader', 'pass-e')
        self.assertEqual(view['status'], 'closed')
        self.assertEqual(view['close_reason'], 'expired')
        self.assertEqual(self.holds(), {})
        self.issue('pass-f', 2)
        self.assertEqual(self.holds(), {'permit-north': 2})

    def test_verification_at_the_deadline_is_still_on_time(self):
        self.issue('pass-due', 2, valid_for=100)
        self.now += 100
        self.assertEqual(self.event('ev-due', 'pass-due', 'verify')['outcome'], 'entered')
        self.now += 1
        self.assertEqual(self.desk.pass_status('reader', 'pass-due')['status'], 'entered')

    def test_on_time_verification_keeps_its_places(self):
        self.issue('pass-t', 4)
        self.now += 300
        self.assertEqual(self.event('ev-t', 'pass-t', 'verify')['outcome'], 'entered')
        for index in range(13):
            self.issue(f'fill-{index}', 1)
        with self.assertRaises(Problem) as failure:
            self.issue('one-more', 1)
        self.assertEqual(failure.exception.code, 'insufficient_capacity')
        self.assertEqual(sum(self.assert_within_capacity().values()), 17)
        view = self.desk.pass_status('reader', 'pass-t')
        self.assertEqual(view['status'], 'entered')
        self.assertEqual(view['holds'], {'permit-north': 4})

    def test_valid_window_is_capped_by_entrance_closing_time(self):
        receipt = self.issue('pass-cap', 1, valid_for=272_000_000)
        self.assertEqual(receipt['valid_until'], 2051193600)

    def test_pass_endpoints_over_http(self):
        with running(self.desk) as site:
            self.assertIn(f'POST {ROOT_ROUTE}/pass', ask(site, '/routes')[1]['routes'])
            status, receipt = ask(site, ROOT_ROUTE + '/pass',
                                  {'pass_id': 'p-1', 'text': '栈道通行', 'party': 2, 'valid_for': 600, 'wind_grade': 4.0})
            self.assertEqual(status, 200)
            self.assertEqual(receipt['status'], 'open')
            self.assertEqual([line['entrance'] for line in receipt['redeemable_at']], ['permit-north'])
            status, event = ask(site, ROOT_ROUTE + '/pass/event', {'event_id': 'e-1', 'pass_id': 'p-1', 'kind': 'verify'})
            self.assertEqual((status, event['outcome']), (200, 'entered'))
            status, view = ask(site, ROOT_ROUTE + '/pass?pass_id=p-1')
            self.assertEqual(status, 200)
            self.assertEqual(view['status'], 'entered')
            self.assertEqual(view['holds'], {'permit-north': 2})
            self.assertEqual(ask(site, ROOT_ROUTE + '/pass?pass_id=stranger')[0], 404)
