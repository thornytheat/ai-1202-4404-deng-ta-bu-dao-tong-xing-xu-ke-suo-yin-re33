from dataclasses import dataclass, field
from math import isfinite


@dataclass(frozen=True)
class EntranceLookupMatch:
    entrance_ref: str
    strengths: tuple[tuple[str, float], ...]
    relevance: float
    coverage: float

    def describe(self):
        return {'relevance': round(self.relevance, 8), 'coverage': round(self.coverage, 6),
                'channels': {entrance_name: round(clearance_value, 6) for entrance_name, clearance_value in self.strengths}}


@dataclass(frozen=True)
class EntranceLookupRetrieval:
    matches: tuple[EntranceLookupMatch, ...]
    context_key: str
    channels: dict[str, int]
    reason: str | None
    diagnostics: dict = field(default_factory=dict)


def valid_scores(scores, access_note_permitted):
    return {entrance_reference: clearance_value for entrance_reference, clearance_value in scores.items() if entrance_reference in access_note_permitted
            and isfinite(clearance_value) and clearance_value > 0}
