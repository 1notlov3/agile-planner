"""Хранение задач и спринтов в локальном файле JSON."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from .models import PRIORITIES, STATUSES, Sprint, Task

DEFAULT_FILE = Path.home() / ".agile_planner.json"


def load(path=None):
    """Отсутствующий файл означает первый запуск. Ошибки чтения не скрываем."""
    path = DEFAULT_FILE if path is None else Path(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], []
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or set(data) != {"tasks", "sprints"}:
            raise ValueError
        if not all(isinstance(items, list) for items in data.values()):
            raise ValueError
        tasks = [Task(**item) for item in data["tasks"]]
        sprints = [Sprint(**item) for item in data["sprints"]]
        ids = {s.id for s in sprints}
        if (len(ids) != len(sprints) or ids != set(range(1, len(sprints) + 1))
                or sum(not s.closed for s in sprints) > 1
                or len({t.id for t in tasks}) != len(tasks)):
            raise ValueError
        for t in tasks:
            if (t.status not in STATUSES or t.priority not in PRIORITIES
                    or type(t.id) is not int or t.id < 1
                    or type(t.points) is not int or t.points < 1
                    or not isinstance(t.title, str) or not t.title.strip()
                    or (t.sprint_id is not None and t.sprint_id not in ids)
                    or (t.sprint_id is None) != (t.status == "backlog")):
                raise ValueError
    except (ValueError, TypeError) as error:
        raise ValueError("проверьте формат файла данных") from error
    return tasks, sprints


def save(tasks, sprints, path=None):
    """Готовим новый файл в той же папке и заменяем исходный после записи."""
    path = DEFAULT_FILE if path is None else Path(path)
    data = {"tasks": [t.to_dict() for t in tasks],
            "sprints": [s.to_dict() for s in sprints]}
    temp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                delete=False) as output:
            temp = Path(output.name)
            json.dump(data, output, ensure_ascii=False, indent=2)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
