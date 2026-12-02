from dataclasses import dataclass

from ..storage import Problem, as_object, key, many, number, whole


@dataclass(frozen=True)
class CoastalClosuresGate:
    selector: str
    subject: str
    kind: str
    entry_from: int
    entry_until: int
    reason: str

    @classmethod
    def read(cls, raw):
        coastal_registry_row = as_object(raw, 'restriction')
        selector = coastal_registry_row.get('selector')
        kind = coastal_registry_row.get('kind')
        if selector not in ('identifier', 'source', 'district', 'category', 'audience'):
            raise Problem('unknown_selector', 'restriction selector is not recognized')
        if (kind not in ('suspend', 'allow') or (selector == 'audience') != (kind == 'allow')):
            raise Problem('unknown_rule', 'allow rules require audience and suspension requires a catalog selector')
        opens = whole(coastal_registry_row.get('opens'), 'opens')
        closes = whole(coastal_registry_row.get('closes'), 'closes')
        if opens >= closes:
            raise Problem('invalid_window', 'restriction must have a positive interval')
        return cls(selector, key(coastal_registry_row.get('subject'), 'subject'), kind, opens, closes,
                   key(coastal_registry_row.get('reason'), 'reason'))


@dataclass(frozen=True)
class CoastalClosuresDemand:
    ranger_zone: str | None
    entrance_class: str | None
    amount: int
    permitted_wind_grade: float | None
    actor: str

    @classmethod
    def read(cls, raw, ranger):
        district = key(raw['district'], 'district') if 'district' in raw else None
        category = key(raw['category'], 'category') if 'category' in raw else None
        amount = whole(raw.get('amount', 1), 'amount', 1, 100_000)
        measure = number(raw['wind_grade'], 'wind_grade') if 'wind_grade' in raw else None
        return cls(district, category, amount, measure, ranger)


@dataclass(frozen=True)
class CoastalClosuresReview:
    accepted: tuple
    reasons: dict[str, int]
    edition: dict
