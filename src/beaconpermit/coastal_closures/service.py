from dataclasses import asdict
from itertools import groupby

from ..storage import Problem, many
from .contracts import CoastalClosuresGate, CoastalClosuresReview
from .eligibility import prefilter


def compiled_gates(coastal_registry_rows):
    warnings = []
    parsed = []
    for position, coastal_registry_row in enumerate(many(coastal_registry_rows, 'rules'), 1):
        try:
            gate = CoastalClosuresGate.read(coastal_registry_row)
            if gate.kind == 'allow':
                parts = gate.subject.split(':')
                if len(parts) != 2 or not all(parts) or parts[0] == 'reader':
                    raise Problem('invalid_grant', 'grant subject must be principal:role')
            parsed.append(gate)
        except Problem as error:
            warnings.append({'row': position, 'reason': error.code})
    from collections import defaultdict

    groups = defaultdict(list)
    for entrance in parsed:
        groups[(entrance.kind,entrance.subject,entrance.selector,entrance.reason)].append((entrance.entry_from,entrance.entry_until))
    output = []
    for (kind,subject,selector,reason), region in sorted(groups.items()):
        end = None
        for left,right in sorted(region):
            if end is None or left > end:
                if end is not None:
                    output.append(CoastalClosuresGate(selector,subject,kind,start,end,reason))
                start,end = left,right
            else:
                end = max(end,right)
        output.append(CoastalClosuresGate(selector,subject,kind,start,end,reason))
    return output, warnings



class CoastalClosuresRestrictions:
    def __init__(self, settings):
        self.settings = settings

    def update(self, coastal_registry_transaction, pass_form):
        rules = pass_form.get('rules')
        parsed, pass_rejects = compiled_gates(rules)
        # An invalid replacement must never silently drop an active closure or ACL.
        if pass_rejects:
            raise Problem('invalid_restrictions', f'invalid policy rows: {pass_rejects}')
        coastal_registry_edition = coastal_registry_transaction.append('restrictions', pass_form.get('expected_generation'), pass_form.get('effective_at'),
                            [asdict(gate) for gate in parsed])
        return {'edition': coastal_registry_edition.marker, 'rules': len(parsed), 'rejected': pass_rejects}

    def apply(self, coastal_registry_transaction, entrance_entries, permit_terms, permit_demand, at):
        coastal_registry_edition = coastal_registry_transaction.edition('restrictions', at=at)
        gates = tuple(CoastalClosuresGate(**rule) for rule in coastal_registry_edition.value or ())
        pass_issued, pass_rejects = prefilter(entrance_entries, gates, permit_terms, permit_demand, at, self.settings)
        return CoastalClosuresReview(pass_issued, pass_rejects, coastal_registry_edition.marker)

    def covers(self, coastal_registry_transaction, ranger_principal, entrance_entries, at):
        from .eligibility import active_policy, blocked

        stored = coastal_registry_transaction.edition('restrictions', at=at)
        grants, suspended = active_policy(tuple(CoastalClosuresGate(**coastal_registry_row) for coastal_registry_row in stored.value or ()), at, ranger_principal)
        return {entrance.entrance_ref for entrance in entrance_entries if entrance.entry_from <= at < entrance.entry_until and
                grants.intersection(entrance.permitted_groups) and not blocked(entrance, suspended)}
