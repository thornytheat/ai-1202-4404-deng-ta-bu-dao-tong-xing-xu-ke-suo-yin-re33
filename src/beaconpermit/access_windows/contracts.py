from dataclasses import dataclass, field


@dataclass(frozen=True)
class AccessWindowsCandidate:
    entry: object
    match: object
    feature: object

    @property
    def entrance_ref(self):
        return self.entry.entrance_ref


@dataclass(frozen=True)
class AccessWindowsLine:
    candidate: AccessWindowsCandidate
    quantity: int
    reason: str

    def describe(self):
        entrance_record = self.candidate.entry
        return {'identifier': entrance_record.entrance_ref, 'title': entrance_record.trail_notice, 'source': entrance_record.source,
                'district': entrance_record.ranger_zone, 'category': entrance_record.entrance_class, 'quantity': self.quantity,
                'reason': self.reason, 'capacity': entrance_record.places_left, 'wind_grade': entrance_record.permitted_wind_grade,
                'until': entrance_record.entry_until, 'signals': self.candidate.feature.describe(),
                'retrieval': self.candidate.match.describe()}


@dataclass(frozen=True)
class AccessWindowsDecision:
    lines: tuple[AccessWindowsLine, ...] = ()
    status: str = 'no_match'
    reasons: dict = field(default_factory=dict)
    details: dict = field(default_factory=dict)

    def describe(self):
        return {'status': self.status, 'items': [line.describe() for line in self.lines],
                'reason_counts': self.reasons, **self.details}


@dataclass(frozen=True)
class AccessWindowsDecisionInput:
    query: object
    demand: object
    at: int
    limit: int
    subject: str
    as_of_receipt: str
    events: tuple[dict, ...]
    control: dict
