from dataclasses import dataclass

from ..storage import Problem, as_object, key


@dataclass(frozen=True)
class EntryNoticeAction:
    action_id: str
    request_id: str
    kind: str
    item_id: str
    note: str | None

    @classmethod
    def read(cls, pass_payload):
        coastal_registry_row = as_object(pass_payload, 'feedback')
        description = key(coastal_registry_row['note'], 'note', 400) if coastal_registry_row.get('note') else None
        kind = key(coastal_registry_row.get('kind'), 'kind')
        item = coastal_registry_row.get('item_id')
        return cls(key(coastal_registry_row.get('action_id'), 'action_id'), key(coastal_registry_row.get('request_id'), 'request_id'),
                   kind, key(item, 'item_id') if item is not None else '', description)


@dataclass(frozen=True)
class EntryNoticeBinding:
    decision_versions: dict
    live_versions: dict
    retrieval_key: str

    def outdated(self, clearance_observed):
        return sorted(section for section, expected in self.live_versions.items() if clearance_observed.get(section) != expected)

    def describe(self):
        return {'query_editions': self.decision_versions, 'live_editions': self.live_versions,
                'retrieval_key': self.retrieval_key}
