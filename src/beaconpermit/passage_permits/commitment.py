from .contracts import PassagePermitPortion


def commit_scope(slots, party):
    """Choose the commitment scope for an in-flight pass.

    slots are the recommended entrances in decision order, each with the places
    still free after earlier holds. A single entrance is preferred so the party
    redeems at one gate; only when no entrance fits alone does the scope pool
    several entrances in recommendation order. Returns None when the combined
    remaining places cannot cover the party.
    """
    if sum(slot.available for slot in slots) < party:
        return None
    for slot in slots:
        if slot.available >= party:
            return (PassagePermitPortion(slot, party),)
    portions = []
    remaining = party
    for slot in slots:
        take = min(slot.available, remaining)
        portions.append(PassagePermitPortion(slot, take))
        remaining -= take
        if not remaining:
            break
    return tuple(portions)
