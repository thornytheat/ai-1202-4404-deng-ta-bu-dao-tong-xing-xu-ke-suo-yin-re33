from dataclasses import dataclass
import unicodedata

from ..storage import Problem, key, whole


def fold(text):
    return unicodedata.normalize('NFKC', text).casefold()


@dataclass(frozen=True)
class TrailNamesLexeme:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class TrailNamesAlias:
    source: str
    target: str
    priority: int
    scope: str

    @classmethod
    def read(cls, pass_form):
        if not isinstance(pass_form, dict):
            raise Problem('invalid_alias', 'alias entries must be objects')
        source = ' '.join(fold(key(pass_form.get('source'), 'source')).split())
        access_note_target = ' '.join(fold(key(pass_form.get('target'), 'target')).split())
        if source == access_note_target:
            raise Problem('identity_alias', source)
        priority = whole(pass_form.get('priority', 0), 'priority', 0, 999)
        scope = key(pass_form.get('scope', '*'), 'scope')
        return cls(source, access_note_target, priority, scope)


@dataclass(frozen=True)
class TrailNamesInquiry:
    text: str
    terms: tuple[str, ...]
    context_terms: tuple[str, ...]
    anchors: tuple[str, ...]
    excluded: tuple[str, ...]
    replacements: tuple[tuple[int, int, str], ...]
    edition: dict
    continuation: bool = False
