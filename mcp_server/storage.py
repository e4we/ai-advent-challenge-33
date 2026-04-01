import json
import os
import tempfile
from pathlib import Path


class JSONStorage:
    def __init__(self, file_path: Path, id_prefix: str) -> None:
        self._file_path = file_path
        self._id_prefix = id_prefix

        if not self._file_path.exists():
            raise FileNotFoundError(f"Data file not found: {self._file_path}")

        # Validate JSON on init
        self._read_file()

    def read_all(self) -> list[dict]:
        """Читает все записи из файла."""
        return self._read_file()

    def get_by_id(self, record_id: str) -> dict | None:
        """Ищет запись по полю 'id'. Возвращает None если не найдена."""
        for record in self._read_file():
            if record["id"] == record_id:
                return record
        return None

    def filter_by(self, **kwargs) -> list[dict]:
        """Фильтрует записи по произвольным полям. None-значения игнорируются."""
        filters = {k: v for k, v in kwargs.items() if v is not None}
        if not filters:
            return self._read_file()

        results = []
        for record in self._read_file():
            if all(record.get(k) == v for k, v in filters.items()):
                results.append(record)
        return results

    def create(self, record: dict) -> dict:
        """Добавляет запись. Генерирует id если не указан."""
        data = self._read_file()

        if "id" not in record:
            record["id"] = self._next_id(data)

        data.append(record)
        self._write_file(data)
        return record

    def update(self, record_id: str, fields: dict) -> dict | None:
        """Обновляет указанные поля записи. Возвращает None если не найдена."""
        data = self._read_file()
        for record in data:
            if record["id"] == record_id:
                record.update(fields)
                self._write_file(data)
                return record
        return None

    def delete(self, record_id: str) -> bool:
        """Удаляет запись по id. Возвращает True если удалена."""
        data = self._read_file()
        new_data = [r for r in data if r["id"] != record_id]
        if len(new_data) == len(data):
            return False
        self._write_file(new_data)
        return True

    def _next_id(self, data: list[dict]) -> str:
        max_num = 0
        for record in data:
            rid = record.get("id", "")
            parts = rid.rsplit("_", 1)
            if len(parts) == 2:
                try:
                    max_num = max(max_num, int(parts[1]))
                except ValueError:
                    pass
        return f"{self._id_prefix}_{max_num + 1:03d}"

    def _read_file(self) -> list[dict]:
        with open(self._file_path, encoding="utf-8") as f:
            return json.load(f)

    def _write_file(self, data: list[dict]) -> None:
        dir_path = self._file_path.parent
        fd, tmp_path = tempfile.mkstemp(dir=str(dir_path), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.write("\n")
            os.replace(tmp_path, self._file_path)
        except BaseException:
            os.unlink(tmp_path)
            raise
