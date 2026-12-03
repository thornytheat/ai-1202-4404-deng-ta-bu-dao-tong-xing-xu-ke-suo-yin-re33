from dataclasses import asdict, dataclass

from ..storage import Problem, as_object, fingerprint, key, number, whole

EVENT_KINDS = ('verify', 'cancel', 'depart')


@dataclass(frozen=True)
class PassagePermitDemand:
    pass_id: str
    subject: str
    text: str
    party: int
    valid_for: int
    at: int | None
    limit: int
    district: str | None
    category: str | None
    wind_grade: float | None
    scope: str | None

    @classmethod
    def read(cls, pass_form, settings, now):
        coastal_registry_row = as_object(pass_form, 'pass request')
        permitted = {'pass_id', 'subject', 'text', 'party', 'valid_for', 'at', 'limit',
                     'district', 'category', 'wind_grade', 'scope'}
        unknown = sorted(coastal_registry_row.keys() - permitted)
        if unknown:
            raise Problem('unrecognized_pass_field', ', '.join(unknown))
        pass_id = key(coastal_registry_row.get('pass_id'), 'pass_id')
        measure = number(coastal_registry_row['wind_grade'], 'wind_grade') if 'wind_grade' in coastal_registry_row else None
        return cls(pass_id=pass_id,
                   subject=key(coastal_registry_row.get('subject', pass_id), 'subject'),
                   text=key(coastal_registry_row.get('text'), 'text', 420),
                   party=whole(coastal_registry_row.get('party', 1), 'party', 1, settings['max_request']),
                   valid_for=whole(coastal_registry_row.get('valid_for', settings.get('pass_ttl', 1800)),
                                   'valid_for', 60, 1_000_000_000),
                   at=whole(coastal_registry_row['at'], 'at', high=now) if 'at' in coastal_registry_row else None,
                   limit=whole(coastal_registry_row.get('limit', settings['display_limit']), 'limit', 1, settings['display_limit']),
                   district=key(coastal_registry_row['district'], 'district') if 'district' in coastal_registry_row else None,
                   category=key(coastal_registry_row['category'], 'category') if 'category' in coastal_registry_row else None,
                   wind_grade=measure,
                   scope=key(coastal_registry_row['scope'], 'scope') if 'scope' in coastal_registry_row else None)

    def digest(self):
        # An omitted time stays absent from the retry signature.
        return fingerprint(asdict(self))

    def issued_at(self, now):
        return self.at if self.at is not None else now

    def permit(self, now):
        # amount stays 1 on purpose: the per-entrance group-size filter would reject the
        # very fragmentation the commitment step is meant to pool across entrances.
        permit = {'request_id': self.pass_id, 'subject': self.subject, 'text': self.text,
                  'amount': 1, 'limit': self.limit, 'at': self.issued_at(now)}
        for entrance_name in ('district', 'category', 'wind_grade', 'scope'):
            clearance_value = getattr(self, entrance_name)
            if clearance_value is not None:
                permit[entrance_name] = clearance_value
        return permit


@dataclass(frozen=True)
class PassagePermitEvent:
    event_id: str
    pass_id: str
    kind: str
    note: str | None

    @classmethod
    def read(cls, pass_form):
        coastal_registry_row = as_object(pass_form, 'pass event')
        kind = key(coastal_registry_row.get('kind'), 'kind')
        if kind not in EVENT_KINDS:
            raise Problem('unknown_pass_event', f'kind must be one of {", ".join(EVENT_KINDS)}')
        note = coastal_registry_row.get('note')
        return cls(key(coastal_registry_row.get('event_id'), 'event_id'),
                   key(coastal_registry_row.get('pass_id'), 'pass_id'), kind,
                   key(note, 'note', 400) if note else None)

    def signature(self):
        return fingerprint(asdict(self))


@dataclass(frozen=True)
class PassagePermitSlot:
    line: object
    available: int

    @property
    def entrance_ref(self):
        return self.line.candidate.entrance_ref

    @property
    def until(self):
        return self.line.candidate.entry.entry_until

    def describe(self, slots):
        entrance_record = self.line.candidate.entry
        return {'entrance': self.entrance_ref, 'slots': slots, 'title': entrance_record.trail_notice,
                'district': entrance_record.ranger_zone, 'category': entrance_record.entrance_class,
                'sheltered': 'sheltered' in entrance_record.inspection_markers,
                'gust_kmh': self.line.candidate.feature.value, 'until': entrance_record.entry_until}


@dataclass(frozen=True)
class PassagePermitPortion:
    slot: PassagePermitSlot
    slots: int

    @property
    def entrance_ref(self):
        return self.slot.entrance_ref
