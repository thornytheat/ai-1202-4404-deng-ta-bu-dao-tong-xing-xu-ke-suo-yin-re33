from collections import OrderedDict
from threading import RLock


class SnapshotReaders:
    def __init__(self, decode, limit=12):
        self._decode = decode
        self._limit = limit
        self._lock = RLock()
        self._recent = OrderedDict()

    def load(self, coastal_registry_edition):
        identity = coastal_registry_edition.generation, coastal_registry_edition.digest
        with self._lock:
            if identity in self._recent:
                self._recent.move_to_end(identity)
                return self._recent[identity]
        entrance_entries = self._decode(coastal_registry_edition)
        with self._lock:
            self._recent[identity] = entrance_entries
            self._recent.move_to_end(identity)
            while len(self._recent) > self._limit:
                self._recent.popitem(last=False)
        return entrance_entries
