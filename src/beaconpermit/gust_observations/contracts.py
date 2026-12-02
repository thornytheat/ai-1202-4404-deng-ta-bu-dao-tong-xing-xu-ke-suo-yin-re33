from dataclasses import dataclass

from ..storage import Problem, as_object, key, number, whole

LABEL = 'gust_kmh'
CURRENT = 'km/h'
LEGACY = 'm/s'


@dataclass(frozen=True)
class GustObservationsObservation:
    entrance_ref: str
    sampled: int
    received: int
    schema: int
    unit: str
    value: float
    origin: str

    @classmethod
    def read(cls, raw):
        coastal_registry_row = as_object(raw, 'observation')
        if coastal_registry_row.get('field') != LABEL:
            raise Problem('unknown_feature', LABEL)
        sampled = whole(coastal_registry_row.get('sampled'), 'sampled')
        received = whole(coastal_registry_row.get('received'), 'received')
        if received < sampled:
            raise Problem('observation_clock_order', 'received before sampling')
        unit = key(coastal_registry_row.get('unit'), 'unit')
        schema = whole(coastal_registry_row.get('schema'), 'schema', 1, 100)
        clearance_value = number(coastal_registry_row.get('value'), 'value')
        return cls(key(coastal_registry_row.get('identifier'), 'identifier'), sampled, received,
                   schema, unit, clearance_value, key(coastal_registry_row.get('origin'), 'origin'))

    @property
    def unique_key(self):
        return self.entrance_ref, self.sampled, self.received, self.schema, self.origin


@dataclass(frozen=True)
class GustObservationsFeature:
    value: float
    source: str
    age: int | None
    reason: str | None
    observations: tuple[tuple[str, int], ...] = ()

    def describe(self):
        return {'field': LABEL, 'value': self.value, 'unit': CURRENT, 'source': self.source,
                'age': self.age, 'reason': self.reason, 'observations': self.observations}
