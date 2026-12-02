from ..storage import fingerprint
from .contracts import EntranceLookupMatch, EntranceLookupRetrieval
from .matching import channel_counts, fractions, fused, hit_spans, inspect, lexical, prepared, secondary


class EntranceLookupFinder:
    def __init__(self, settings):
        self.settings = settings

    def search(self, permit_terms, entrance_entries, versions):
        # The key describes the filtered index, not any hidden documents or other requests.
        cue = tuple(dict.fromkeys((*permit_terms.terms, *permit_terms.context_terms)))
        support = [entrance.entrance_ref for entrance in entrance_entries]
        context = fingerprint({'query': cue, 'index_inputs': versions, 'eligible': sorted(support)})
        if not entrance_entries:
            return EntranceLookupRetrieval((), context, {}, 'all_candidates_filtered')
        postings, lengths = prepared(tuple(entrance_entries), fingerprint(versions))
        phrase = lexical(postings, lengths, cue)
        extra = secondary(permit_terms, entrance_entries, cue)
        head = self.settings['per_channel']
        channels = {'terms': phrase, 'phrase_chain': extra}
        if permit_terms.context_terms and not set(permit_terms.context_terms) <= set(permit_terms.terms):
            channels['prior_turn'] = lexical(postings, lengths, permit_terms.context_terms)
        return self.combine(channels, set(support), (postings,lengths), cue, context, head, permit_terms, entrance_entries)

    def combine(self, channels, access_note_permitted, index, cue, context, head, permit_terms, entrance_entries):
        coastal_registry_rows = fused(channels, access_note_permitted, self.settings['rrf_floor'], head)
        portion = fractions(index[0], cue, coastal_registry_rows)
        picks = []
        for entrance_reference, values in coastal_registry_rows.items():
            relevance = sum(values[channel] * self.settings['weights'].get(channel, 1.0) for channel in values)
            picks.append(EntranceLookupMatch(entrance_reference, tuple(sorted(values.items())), relevance, portion.get(entrance_reference, 0.0)))
        picks.sort(key=lambda item: (-item.relevance, -item.coverage, item.entrance_ref))
        pass_issued = tuple(picks[:self.settings['candidate_limit']])
        counts = channel_counts(coastal_registry_rows, channels)
        return EntranceLookupRetrieval(pass_issued, context, counts, None if pass_issued else 'no_relevant_terms',
                         inspect(permit_terms,index,pass_issued,entrance_entries) | {'title_matches':hit_spans(entrance_entries,pass_issued,cue)})
