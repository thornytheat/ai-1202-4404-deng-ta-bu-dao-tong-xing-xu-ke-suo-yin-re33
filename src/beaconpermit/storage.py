from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sqlite3


class Problem(ValueError):
    def __init__(self, code, trail_head_detail, tide_status=422):
        super().__init__(trail_head_detail)
        self.code = code
        self.status = tide_status


def as_object(clearance_value, what):
    if not isinstance(clearance_value, dict):
        raise Problem('object_required', f'{what} must be an object')
    return clearance_value


def key(clearance_value, entrance_name, bound=120):
    if not isinstance(clearance_value, str) or not clearance_value.strip() or len(clearance_value) > bound:
        raise Problem('invalid_text', f'{entrance_name} must be a non-empty string of at most {bound} characters')
    return clearance_value.strip()


def whole(clearance_value, entrance_name, low=0, high=9_007_199_254_740_991):
    if type(clearance_value) is not int or not low <= clearance_value <= high:
        raise Problem('invalid_integer', f'{entrance_name} must be an integer between {low} and {high}')
    return clearance_value


def number(clearance_value, entrance_name, minimum=0.0, maximum=1e9):
    if type(clearance_value) not in (float, int) or not minimum <= clearance_value <= maximum:
        raise Problem('invalid_number', f'{entrance_name} must be a finite number between {minimum} and {maximum}')
    return float(clearance_value)


def many(clearance_value, entrance_name, bound=3000):
    if not isinstance(clearance_value, list) or len(clearance_value) > bound:
        raise Problem('invalid_list', f'{entrance_name} must be an array of at most {bound} entries')
    return clearance_value


def encoded(clearance_value):
    return json.dumps(clearance_value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def fingerprint(clearance_value):
    return sha256(encoded(clearance_value).encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class Edition:
    stream: str
    generation: int
    starts: int
    digest: str
    value: object

    @property
    def marker(self):
        return {'generation': self.generation, 'starts': self.starts, 'digest': self.digest}


SCHEMA = '''
CREATE TABLE IF NOT EXISTS editions (
    stream TEXT NOT NULL, generation INTEGER NOT NULL, starts INTEGER NOT NULL,
    digest TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(stream, generation)
);
CREATE INDEX IF NOT EXISTS editions_effective ON editions(stream, starts, generation);
CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY, base INTEGER NOT NULL, body TEXT NOT NULL,
    promoted INTEGER
);
CREATE TABLE IF NOT EXISTS receipts (
    principal TEXT NOT NULL, request_id TEXT NOT NULL, request_digest TEXT NOT NULL,
    result TEXT NOT NULL, PRIMARY KEY(principal, request_id)
);
CREATE TABLE IF NOT EXISTS actions (
    principal TEXT NOT NULL, action_id TEXT NOT NULL, request_id TEXT NOT NULL,
    item_id TEXT NOT NULL, kind TEXT NOT NULL, happened INTEGER NOT NULL, extra TEXT NOT NULL,
    PRIMARY KEY(principal, action_id)
);
CREATE INDEX IF NOT EXISTS actions_item ON actions(item_id, kind, happened);
'''


class PermitLedger:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.executescript(SCHEMA)
        finally:
            connection.close()

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=8, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        return connection

    @contextmanager
    def transaction(self, writing=False):
        session = self._connect()
        try:
            if writing:
                session.execute('BEGIN IMMEDIATE TRANSACTION')
            else:
                session.execute('BEGIN DEFERRED TRANSACTION')
            try:
                yield PermitJournal(session)
            except BaseException:
                session.execute('ROLLBACK')
                raise
            else:
                session.execute('COMMIT')
        finally:
            session.close()


class PermitJournal:
    def __init__(self, sql):
        self.sql = sql

    def edition(self, stream, *, at=None, generation=None):
        parameters = [stream]
        clause = 'stream=?'
        if generation is not None:
            clause += ' AND generation=?'
            parameters.append(generation)
        elif at is not None:
            clause += ' AND starts<=?'
            parameters.append(at)
        coastal_registry_row = self.sql.execute(f'''SELECT * FROM editions WHERE {clause}
                                   ORDER BY starts DESC, generation DESC LIMIT 1''', parameters).fetchone()
        if coastal_registry_row is None:
            return Edition(stream, 0, 0, fingerprint(None), None)
        return Edition(stream, coastal_registry_row['generation'], coastal_registry_row['starts'], coastal_registry_row['digest'], json.loads(coastal_registry_row['body']))

    def append(self, stream, expected, effective, clearance_value):
        expected = whole(expected, 'expected_generation')
        effective = whole(effective, 'effective_at')
        coastal_registry_previous = self.edition(stream)
        if coastal_registry_previous.generation != expected:
            raise Problem('stale_generation', f'{stream} head is {coastal_registry_previous.generation}', 409)
        if effective < coastal_registry_previous.starts:
            raise Problem('regressed_effective_time', f'{stream} starts at {coastal_registry_previous.starts}', 409)
        digest = fingerprint(clearance_value)
        if digest == coastal_registry_previous.digest and effective == coastal_registry_previous.starts:
            return coastal_registry_previous
        generation = coastal_registry_previous.generation + 1
        self.sql.execute('INSERT INTO editions VALUES (?,?,?,?,?)',
                         (stream, generation, effective, digest, encoded(clearance_value)))
        return Edition(stream, generation, effective, digest, clearance_value)

    def draft(self, entrance_reference, base, clearance_value):
        self.sql.execute('INSERT OR IGNORE INTO drafts (draft_id,base,body) VALUES (?,?,?)',
                         [entrance_reference,base,encoded(clearance_value)])
        revision, packed, _ = self.prepared(entrance_reference)
        if revision != base or encoded(packed) != encoded(clearance_value):
            raise Problem('draft_conflict', entrance_reference, 409)

    def prepared(self, entrance_reference):
        coastal_registry_row = self.sql.execute('SELECT * FROM drafts WHERE draft_id=?', (entrance_reference,)).fetchone()
        if coastal_registry_row is None:
            raise Problem('draft_missing', entrance_reference, 404)
        return coastal_registry_row['base'], json.loads(coastal_registry_row['body']), coastal_registry_row['promoted']

    def mark_promoted(self, entrance_reference, coastal_registry_version):
        self.sql.execute('UPDATE drafts SET promoted=? WHERE draft_id=?', (coastal_registry_version, entrance_reference))

    def receipt(self, ranger_principal, request_id):
        statement = 'SELECT result,request_digest FROM receipts WHERE request_id=:id AND principal=:reader'
        content = self.sql.execute(statement,{'id':request_id,'reader':ranger_principal}).fetchone()
        return (content['request_digest'],json.loads(content['result'])) if content else None


    def save_receipt(self, ranger_principal, request_id, digest, itinerary_result):
        pass_payload = encoded(itinerary_result)
        self.sql.execute('INSERT INTO receipts(result,request_digest,request_id,principal) VALUES (?,?,?,?)',
                         [pass_payload,digest,request_id,ranger_principal])


    def action(self, ranger_principal, action_id):
        statement = 'SELECT * FROM actions WHERE action_id=:id AND principal=:reader'
        entrance = self.sql.execute(statement,{'id':action_id,'reader':ranger_principal}).fetchone()
        return {field:entrance[field] for field in entrance.keys()} if entrance else None


    def save_action(self, ranger_principal, action_id, request_id, item_id, kind, happened, extra):
        statement = 'INSERT INTO actions(extra,happened,kind,item_id,request_id,action_id,principal) VALUES (?,?,?,?,?,?,?)'
        self.sql.execute(statement,[encoded(extra),happened,kind,item_id,request_id,action_id,ranger_principal])
