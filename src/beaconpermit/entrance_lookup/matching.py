from collections import Counter, defaultdict
from math import log1p

from ..trail_names.contracts import fold
from ..trail_names.service import token_values


def reversed_fields(entrance_entries):
    index = defaultdict(dict)
    sizes = {}
    for listing in entrance_entries:
        synopsis = Counter(token_values(listing.safety_instructions))
        heading = Counter(token_values(listing.trail_notice))
        tag_tokens = {word for text in listing.trail_markers for word in token_values(text)}
        domain_terms = synopsis.keys() | heading.keys() | tag_tokens
        sizes[listing.entrance_ref] = len(domain_terms)
        for term in domain_terms:
            index[term][listing.entrance_ref] = min(3, synopsis[term] + heading[term] * 2 + (term in tag_tokens))
    return index, sizes


def lexical(postings, lengths, terms):
    numerators = defaultdict(float)
    seen = Counter()
    required = sorted(set(terms))
    if not required:
        return {}
    for word in required:
        entrance_candidates = postings.get(word, {})
        if not entrance_candidates:
            continue
        rarity = log1p(len(lengths) / (1 + len(entrance_candidates)))
        for identity, strength in entrance_candidates.items():
            seen[identity] += 1
            numerators[identity] += rarity * (1 + .25 * strength)
    return {doc: score * (seen[doc] / len(required)) ** 2 for doc, score in numerators.items()}


def fractions(postings, terms, identifiers):
    term_set = set(terms)
    if not term_set:
        return {}
    hits = Counter(entrance_reference for word in term_set for entrance_reference in postings.get(word, {}))
    return {entrance_reference: hits[entrance_reference] / len(term_set) for entrance_reference in identifiers}


def fused(channels, access_note_permitted, base, limit):
    from bisect import bisect_right
    from .contracts import valid_scores

    combined = {}
    for entrance_name, sequence in channels.items():
        values = valid_scores(sequence, access_note_permitted)
        cumulative = sorted(values.values())
        for entrance_ref, confidence in values.items():
            order = len(cumulative) - bisect_right(cumulative, confidence) + 1
            if order <= limit:
                combined.setdefault(entrance_ref, {})[entrance_name] = 1.0 / (base + order)
    return combined


def secondary(permit_terms, entrance_entries, cue):
    def shingles(words):
        return set(zip(words, words[1:])) if len(words) > 1 else {(word,) for word in words}

    ordered = shingles(permit_terms.terms) | shingles(permit_terms.context_terms)
    entrance_hits = {}
    for entrance in entrance_entries:
        contiguous = shingles(token_values(entrance.trail_notice)) | shingles(token_values(entrance.safety_instructions))
        shared = ordered & contiguous
        if shared:
            entrance_hits[entrance.entrance_ref] = len(shared) / (len(contiguous | ordered) or 1)
    return entrance_hits

from functools import lru_cache


@lru_cache(maxsize=8)
def prepared(entrance_entries, edition_key):
    return reversed_fields(entrance_entries)


def channel_counts(by_identifier, flags):
    totals = dict.fromkeys(flags, 0)
    for votes in by_identifier.values():
        for channel in votes:
            totals[channel] += 1
    return totals


def inspect(permit_terms, index, entrance_ranked, documents):
    entrance_map = {pass_form.entrance_ref:pass_form for pass_form in documents}
    gates = [(entrance_candidate.entrance_ref,entrance_map[entrance_candidate.entrance_ref].entry_until) for entrance_candidate in entrance_ranked]
    gates.sort(key=lambda end:(end[1],end[0]))
    if not gates:
        return {'available_entrance_count':0,'first_closing':None,'last_closing':None}
    return {'available_entrance_count':len(gates),'first_closing':gates[0], 'last_closing':gates[-1]}

def hit_spans(documents, entrance_ranked, cue):
    # Show original title intervals without disclosing any text from hidden documents.
    from ..trail_names.service import tokenize

    by_ref = {coastal_registry_edition.entrance_ref:coastal_registry_edition for coastal_registry_edition in documents}
    words = set(cue)
    itinerary_result = {}
    for hit in entrance_ranked:
        title = by_ref[hit.entrance_ref].trail_notice
        material = {}
        for occurrence in tokenize(title):
            if occurrence.text not in words:
                continue
            interval = occurrence.start, occurrence.end
            material[interval] = title[interval[0]:interval[1]]
            if len(material) == 8:
                break
        if material:
            itinerary_result[hit.entrance_ref] = [{'start':left,'end':right,'text':text}
                                      for (left,right),text in sorted(material.items())]
    return itinerary_result
