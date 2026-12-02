from .history import freshness, partition_observations, reconcile, select, selection_counts


class GustObservationsObservations:
    def __init__(self, settings):
        self.settings = settings

    def append(self, coastal_registry_transaction, pass_form):
        latest = coastal_registry_transaction.edition('observations')
        coastal_registry_rows, pass_rejects = reconcile(latest.value or (), pass_form.get('rows'))
        actual = coastal_registry_transaction.append('observations', pass_form.get('expected_generation'), pass_form.get('effective_at'), coastal_registry_rows)
        return {'edition': actual.marker, 'stored': len(coastal_registry_rows), 'rejected': pass_rejects}

    def at(self, coastal_registry_transaction, entrance_entries, as_of):
        active = coastal_registry_transaction.edition('observations',at=as_of)
        partition = partition_observations(active,entrance_entries)
        reading = {entrance_record.entrance_ref:select(partition.get(entrance_record.entrance_ref,()),as_of,entrance_record.typical_gust_kmh,self.settings)
                   for entrance_record in entrance_entries}
        return active.marker, reading
