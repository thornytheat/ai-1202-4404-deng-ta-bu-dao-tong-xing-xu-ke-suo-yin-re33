from ..read_catalog import SnapshotReaders
from ..storage import Problem, key, whole
from .changes import consolidate, restore_heads, visible_entries


class PermitPublicationCatalog:
    def __init__(self):
        self.snapshots = SnapshotReaders(visible_entries)

    def stage(self, coastal_registry_transaction, pass_form):
        entrance_ref = key(pass_form.get('draft'),'draft')
        parent = whole(pass_form.get('expected_generation'),'expected_generation')
        access_note_target = coastal_registry_transaction.edition('catalog',generation=parent)
        if access_note_target.generation != parent:
            raise Problem('unknown_generation',str(parent),404)
        ledger = coastal_registry_transaction.edition('catalog').generation
        if parent != ledger and coastal_registry_transaction.sql.execute('SELECT draft_id FROM drafts WHERE draft_id=?',(entrance_ref,)).fetchone() is None:
            raise Problem('stale_generation',f'catalog head is {ledger}',409)
        stored, faults, members = consolidate(pass_form.get('changes'),access_note_target.value or {})
        review = {'updates':members,'snapshot':stored,'refused':faults}
        coastal_registry_transaction.draft(entrance_ref,parent,review)
        return {'base':parent,'draft':entrance_ref,'updated':members,'rejected':faults}

    def publish(self, coastal_registry_transaction, pass_form):
        entrance_ref = key(pass_form.get('draft'),'draft')
        valid_from = whole(pass_form.get('effective_at'),'effective_at')
        baseline, queued, confirmed = coastal_registry_transaction.prepared(entrance_ref)
        if confirmed is not None:
            committed = coastal_registry_transaction.edition('catalog',generation=confirmed)
            same_schedule = committed.starts == valid_from
            if not same_schedule:
                raise Problem('publication_conflict',entrance_ref,409)
            return {'draft':entrance_ref,'edition':committed.marker}
        changes = queued['updates']
        if len(changes) == 0:
            raise Problem('no_catalog_changes','catalog checkpoint must advance to publish',409)
        stamped = coastal_registry_transaction.append('catalog',baseline,valid_from,queued['snapshot'])
        coastal_registry_transaction.mark_promoted(entrance_ref,stamped.generation)
        return {'draft':entrance_ref,'edition':stamped.marker}

    def restore(self, coastal_registry_transaction, pass_form):
        desired = whole(pass_form.get('target_generation'), 'target_generation', 1)
        baseline = coastal_registry_transaction.edition('catalog', generation=desired)
        if baseline.generation == 0:
            raise Problem('unknown_generation', str(desired), 404)
        latest = coastal_registry_transaction.edition('catalog')
        head = restore_heads(baseline.value, latest.value)
        coastal_registry_edition = coastal_registry_transaction.append('catalog', pass_form.get('expected_generation'), pass_form.get('effective_at'), head)
        return {'restored_from': desired, 'edition': coastal_registry_edition.marker}

    def at(self, coastal_registry_transaction, at):
        coastal_registry_version = coastal_registry_transaction.edition('catalog', at=at)
        return coastal_registry_version.marker, self.snapshots.load(coastal_registry_version)
