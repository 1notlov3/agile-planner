"""Проверка границ спринта, командной строки и сохранности файла."""

import io
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agile_planner import cli, storage
from agile_planner.planner import Planner


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.p = Planner()
        self.t = self.p.add_task("Пример", 3)

    def test_bad_duration(self):
        for n in (0, -2, 0.5, True, 10**12):
            with self.subTest(n=n), self.assertRaises(ValueError):
                self.p.start_sprint("A", n)
        self.assertFalse(self.p.sprints)

    def test_empty_goal(self):
        with self.assertRaises(ValueError):
            self.p.start_sprint("   ")

    def test_one_day_at_year_boundary(self):
        s = self.p.start_sprint("План", 1, date(2026, 12, 31))
        self.assertEqual(s.end, "2027-01-01")

    def test_bad_estimate(self):
        for n in (0, -2, True, 1.5):
            with self.subTest(n=n), self.assertRaises(ValueError):
                self.p.add_task("Тест", n)
        self.assertEqual(len(self.p.tasks), 1)

    def test_unplanned_move(self):
        for active in (False, True):
            if active:
                self.p.start_sprint("План")
            for state in ("todo", "in_progress", "done"):
                with self.subTest(state=state), self.assertRaises(ValueError):
                    self.p.move(1, state)
        self.assertEqual(self.p.backlog(), [self.t])
        self.assertEqual(self.t.status, "backlog")
        self.assertIsNone(self.t.done_date)

    def test_no_sprint(self):
        with self.assertRaises(RuntimeError):
            self.p.plan(1)
        with self.assertRaises(RuntimeError):
            self.p.close_sprint()
        self.assertEqual(self.p.velocity(), 0)

    def test_invalid_board_column(self):
        self.p.start_sprint("A")
        self.p.plan(1)
        for state in ("backlog", "blocked"):
            with self.assertRaises(ValueError):
                self.p.move(1, state)
        self.assertEqual(self.p.board()["todo"], [self.t])

    def test_plan_twice(self):
        self.p.start_sprint("A")
        self.p.plan(1)
        self.p.move(1, "in_progress")
        with self.assertRaises(ValueError):
            self.p.plan(1)
        self.assertEqual(self.t.status, "in_progress")

    def test_two_sprints(self):
        self.p.add_task("Вторая", 4)
        self.p.start_sprint("A")
        self.p.plan(1)
        self.p.plan(2)
        self.p.move(1, "done")
        self.p.close_sprint()
        self.assertEqual([t.id for t in self.p.backlog()], [2])
        self.p.start_sprint("Б")
        self.p.plan(2)
        self.p.move(2, "done")
        self.assertEqual(self.p.velocity(), 3)
        self.p.close_sprint()
        self.assertEqual(self.p.velocity(), 3.5)


class Commands(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "example.json"
        target = patch.object(storage, "DEFAULT_FILE", self.file)
        target.start()
        self.addCleanup(target.stop)

    def call(self, *args, code=0):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(args), code)
        return out.getvalue()

    def test_read_only(self):
        self.call("board")
        self.call("backlog")
        self.assertFalse(self.file.exists())

    def test_round_trip(self):
        self.call("add", "Схема", "-p", "3", "--priority", "high")
        self.assertIn("Схема", self.call("backlog"))
        self.call("sprint", "Итерация", "-d", "7")
        self.call("plan", "1")
        self.call("move", "1", "in_progress")
        self.assertIn("Схема", self.call("board"))
        self.call("move", "1", "done")
        self.assertIn("3 SP", self.call("close"))
        self.assertTrue(storage.load()[1][0].closed)

    def test_invalid_command_keeps_file(self):
        self.call("add", "Тест")
        old = self.file.read_bytes()
        self.call("move", "1", "done", code=1)
        self.call("sprint", "A", "-d", "0", code=1)
        self.call("move", "99", "todo", code=1)
        self.assertEqual(self.file.read_bytes(), old)

    def test_bad_json(self):
        for raw in (b"[", b"{}", b"null", b'{"tasks":[{}],"sprints":[]}'):
            self.file.write_bytes(raw)
            self.call("add", "Тест", code=1)
            self.assertEqual(self.file.read_bytes(), raw)

    def test_failed_replace(self):
        self.call("add", "Тест")
        old = self.file.read_bytes()
        with patch.object(Path, "replace", side_effect=OSError("нет доступа")):
            msg = self.call("add", "Новая", code=1)
        self.assertNotIn("Добавлена", msg)
        self.assertEqual(self.file.read_bytes(), old)
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])
