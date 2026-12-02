from dataclasses import dataclass

from ..storage import Problem, as_object, key, many, number, whole

MEASURE = 'wind_grade'


def words(coastal_registry_row, field, default=None):
    supplied = coastal_registry_row.get(field, [] if default is None else default)
    return tuple(sorted({key(clearance_value, field) for clearance_value in many(supplied, field, 64)}))


@dataclass(frozen=True)
class PermitPublicationEntry:
    entrance_ref: str
    trail_notice: str
    safety_instructions: str
    source: str
    ranger_zone: str
    entrance_class: str
    trail_markers: tuple[str, ...]
    permitted_groups: tuple[str, ...]
    entry_from: int
    entry_until: int
    places_left: int
    permitted_wind_grade: float
    typical_gust_kmh: float
    signoff_grade: float
    inspection_markers: tuple[str, ...]
    signed_permit: str

    @classmethod
    def read(cls, raw):
        coastal_registry_row = as_object(raw, 'catalog entry')
        opens = whole(coastal_registry_row.get('opens'), 'opens')
        closes = whole(coastal_registry_row.get('closes'), 'closes')
        if closes <= opens:
            raise Problem('invalid_window', 'entry closes must be after opens')
        return cls(
            entrance_ref=key(coastal_registry_row.get('identifier'), 'identifier'), trail_notice=key(coastal_registry_row.get('title'), 'title', 240),
            safety_instructions=key(coastal_registry_row.get('detail'), 'detail', 3000), source=key(coastal_registry_row.get('source'), 'source'),
            ranger_zone=key(coastal_registry_row.get('district'), 'district'), entrance_class=key(coastal_registry_row.get('category'), 'category'),
            trail_markers=words(coastal_registry_row, 'tags'), permitted_groups=words(coastal_registry_row, 'audience', ['public']),
            entry_from=opens, entry_until=closes, places_left=whole(coastal_registry_row.get('capacity'), 'capacity', 0, 1_000_000),
            permitted_wind_grade=number(coastal_registry_row.get(MEASURE), MEASURE), typical_gust_kmh=number(coastal_registry_row.get('fallback'), 'fallback'),
            signoff_grade=number(coastal_registry_row.get('quality'), 'quality', 0.0, 1.0), inspection_markers=words(coastal_registry_row, 'flags'),
            signed_permit=key(coastal_registry_row.get('partner', coastal_registry_row.get('source')), 'partner'),
        )

    @classmethod
    def from_snapshot(cls, coastal_registry_row):
        return cls(**(coastal_registry_row | {field: tuple(coastal_registry_row[field]) for field in ('trail_markers', 'permitted_groups', 'inspection_markers')}))


@dataclass(frozen=True)
class PermitPublicationChange:
    row: int
    entrance_ref: str
    sequence: int
    entry: PermitPublicationEntry | None
