from collections import defaultdict
from unicodedata import category

from .contracts import TrailNamesLexeme, fold


def tokenize(text):
    char_map = []
    begin = None
    for cursor, char in enumerate(text):
        if begin is None:
            begin = cursor
        if cursor + 1 < len(text) and (category(text[cursor+1]).startswith('M') or text[cursor+1] == '\u200d'):
            continue
        for item in fold(text[begin:cursor+1]):
            char_map.append(TrailNamesLexeme(item,begin,cursor+1))
        begin = None
    tide_current = []
    route_records = []
    for glyph in char_map:
        if glyph.text.isascii() and glyph.text.isalnum():
            tide_current.append(glyph)
            continue
        if tide_current:
            route_records.append(TrailNamesLexeme(''.join(word.text for word in tide_current),tide_current[0].start,tide_current[-1].end))
            tide_current = []
        if glyph.text.isalnum() or category(glyph.text).startswith('S'):
            route_records.append(glyph)
    if tide_current:
        route_records.append(TrailNamesLexeme(''.join(word.text for word in tide_current),tide_current[0].start,tide_current[-1].end))
    return tuple(route_records)


def token_values(text):
    return tuple(token.text for token in tokenize(text))


def match_table(tokens, rules):
    nodes = {}
    for entrance in rules:
        path = nodes
        for part in token_values(entrance.source):
            path = path.setdefault(part, {})
        path.setdefault(None,[]).append(entrance)
    found = defaultdict(list)
    for start in range(len(tokens)):
        if start and tokens[start-1].end > tokens[start].start:
            continue
        node = nodes
        for cursor in range(start, len(tokens)):
            node = node.get(tokens[cursor].text)
            if node is None:
                break
            right = cursor+1
            if right == len(tokens) or tokens[cursor].end <= tokens[right].start:
                found[start].extend((right,entrance_record) for entrance_record in node.get(None, ()))
    return {start:entrance_entries for start,entrance_entries in found.items() if entrance_entries}


def compile_rules(coastal_registry_rows):
    active = {}
    for rule in coastal_registry_rows:
        signature = (rule.scope, token_values(rule.source))
        old = active.get(signature)
        if old is None or (-rule.priority, rule.target, rule.source) < (-old.priority, old.target, old.source):
            active[signature] = rule
    return tuple(active[k] for k in sorted(active))


def rewrite_spans(tokens, rules):
    """Maximize total priority over competing and overlapping phrase replacements."""
    entrance_hits = match_table(tokens, rules)
    best = [(0, 0, ()) for _ in range(len(tokens) + 1)]
    for cursor in range(len(tokens) - 1, -1, -1):
        alternatives = [best[cursor + 1]]
        for stop, rule in entrance_hits.get(cursor, ()):
            score, covered, remain = best[stop]
            location = (tokens[cursor].start, tokens[stop - 1].end, rule.target)
            alternatives.append((score + rule.priority + 1, covered + stop - cursor, (location,) + remain))
        best[cursor] = min(alternatives, key=lambda option: (-option[0], -option[1], option[2]))
    return best[0][2]
