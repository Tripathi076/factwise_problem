import json
import logging
import os
import uuid

from .errors import NotFoundError, StorageError

logger = logging.getLogger(__name__)


class Collection:
    """One JSON file holding {id: record}, loaded lazily and cached in memory.

    Callers change a record returned by get()/all() and then call save().
    If writing fails the cache is dropped, so memory never keeps changes
    that are not on disk.
    """

    def __init__(self, path, label):
        self.path = path
        self.label = label
        self._records = None

    def _data(self):
        if self._records is None:
            self._records = self._read()
        return self._records

    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            logger.error("Cannot read %s: %s", self.path, exc)
            raise StorageError(f"Stored {self.label} data cannot be read") from exc
        if not isinstance(data, dict) or not all(isinstance(r, dict) for r in data.values()):
            logger.error("Unexpected structure in %s", self.path)
            raise StorageError(f"Stored {self.label} data is corrupted")
        return data

    def get(self, record_id):
        record = self._data().get(record_id)
        if record is None:
            raise NotFoundError(f"{self.label.capitalize()} '{record_id}' not found")
        return record

    def all(self):
        return list(self._data().values())

    def add(self, record):
        records = self._data()
        record_id = uuid.uuid4().hex
        while record_id in records:
            record_id = uuid.uuid4().hex
        record["id"] = record_id
        records[record_id] = record
        self.save()
        return record

    def save(self):
        tmp_path = f"{self.path}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(json.dumps(self._records))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self.path)
        except OSError as exc:
            self._records = None
            logger.error("Cannot write %s: %s", self.path, exc)
            raise StorageError(f"Could not save {self.label} data") from exc


class Store:
    """All collections of the planner, kept in one directory."""

    def __init__(self, directory):
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError as exc:
            raise StorageError(f"Storage directory is not usable: {exc}") from exc
        self.users = Collection(os.path.join(directory, "users.json"), "user")
        self.teams = Collection(os.path.join(directory, "teams.json"), "team")
        self.boards = Collection(os.path.join(directory, "boards.json"), "board")
        self.tasks = Collection(os.path.join(directory, "tasks.json"), "task")
