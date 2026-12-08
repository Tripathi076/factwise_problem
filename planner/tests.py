import json
import os
import shutil
import tempfile
import unittest

from .api import PlannerApi
from .boards import BoardService
from .errors import ConflictError, NotFoundError, StorageError, ValidationError
from .storage import Store
from .teams import TeamService
from .users import UserService


class PlannerTestCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.db_dir = os.path.join(self.root, "db")
        self.out_dir = os.path.join(self.root, "out")
        self.addCleanup(shutil.rmtree, self.root)
        self.start()

    def start(self):
        """(Re)create the services on the same directories, like an app restart."""
        store = Store(self.db_dir)
        self.users = UserService(store)
        self.teams = TeamService(store)
        self.boards = BoardService(store, self.out_dir)

    def call(self, method, payload):
        result = method(json.dumps(payload))
        return json.loads(result)

    def make_user(self, name, display_name=None):
        return self.call(self.users.create_user, {"name": name, "display_name": display_name or name})["id"]

    def make_team(self, name, admin, description="d"):
        return self.call(self.teams.create_team, {"name": name, "description": description, "admin": admin})["id"]

    def make_board(self, team_id, name="Sprint 1"):
        return self.call(self.boards.create_board, {"name": name, "description": "b", "team_id": team_id})["id"]

    def make_task(self, board_id, user_id, title="Task 1", **extra):
        return self.call(
            self.boards.add_task,
            {"board_id": board_id, "user_id": user_id, "title": title, "description": "t", **extra},
        )["id"]


class UserTests(PlannerTestCase):
    def test_create_describe_list(self):
        uid = self.make_user("alice", "Alice A")
        described = self.call(self.users.describe_user, {"id": uid})
        self.assertEqual(described["name"], "alice")
        self.assertEqual(described["display_name"], "Alice A")
        self.assertIn("creation_time", described)
        listed = json.loads(self.users.list_users())
        self.assertEqual([u["name"] for u in listed], ["alice"])

    def test_duplicate_name_rejected(self):
        self.make_user("alice")
        with self.assertRaises(ConflictError):
            self.make_user("alice")

    def test_invalid_input(self):
        bad_requests = [
            "not json",
            "[]",
            "{}",
            json.dumps({"name": "", "display_name": "x"}),
            json.dumps({"name": "   ", "display_name": "x"}),
            json.dumps({"name": 5, "display_name": "x"}),
            json.dumps({"name": "x" * 65, "display_name": "x"}),
            json.dumps({"name": "x", "display_name": "y" * 65}),
            json.dumps({"name": "x"}),
        ]
        for request in bad_requests:
            with self.subTest(request=request), self.assertRaises(ValidationError):
                self.users.create_user(request)
        with self.assertRaises(ValidationError):
            self.users.create_user(None)

    def test_name_with_max_length_accepted(self):
        self.make_user("x" * 64)

    def test_unknown_user(self):
        with self.assertRaises(NotFoundError):
            self.users.describe_user(json.dumps({"id": "missing"}))

    def test_update(self):
        uid = self.make_user("alice")
        self.call(self.users.update_user, {"id": uid, "user": {"display_name": "New"}})
        self.assertEqual(self.call(self.users.describe_user, {"id": uid})["display_name"], "New")
        # sending the same name is fine, changing it is not
        self.call(self.users.update_user, {"id": uid, "user": {"name": "alice", "display_name": "N2"}})
        with self.assertRaises(ValidationError):
            self.call(self.users.update_user, {"id": uid, "user": {"name": "bob"}})
        with self.assertRaises(ValidationError):
            self.call(self.users.update_user, {"id": uid, "user": {}})
        with self.assertRaises(ValidationError):
            self.call(self.users.update_user, {"id": uid, "user": {"display_name": ""}})
        with self.assertRaises(ValidationError):
            self.call(self.users.update_user, {"id": uid, "user": {"nickname": "x"}})
        with self.assertRaises(NotFoundError):
            self.call(self.users.update_user, {"id": "missing", "user": {"display_name": "x"}})
        self.assertEqual(self.call(self.users.describe_user, {"id": uid})["display_name"], "N2")


class TeamTests(PlannerTestCase):
    def test_create_describe_list_update(self):
        admin = self.make_user("admin")
        tid = self.make_team("Alpha", admin)
        team = self.call(self.teams.describe_team, {"id": tid})
        self.assertEqual((team["name"], team["admin"]), ("Alpha", admin))
        self.assertEqual(len(json.loads(self.teams.list_teams())), 1)

        other = self.make_user("other")
        self.make_team("Beta", other)
        self.call(self.teams.update_team, {"id": tid, "team": {"name": "Alpha2", "description": "new", "admin": other}})
        team = self.call(self.teams.describe_team, {"id": tid})
        self.assertEqual((team["name"], team["description"], team["admin"]), ("Alpha2", "new", other))
        # new admin became a member
        members = [u["id"] for u in json.loads(self.teams.list_team_users(json.dumps({"id": tid})))]
        self.assertEqual(members, [admin, other])

    def test_team_validation(self):
        admin = self.make_user("admin")
        self.make_team("Alpha", admin)
        with self.assertRaises(ConflictError):
            self.make_team("Alpha", admin)
        with self.assertRaises(NotFoundError):
            self.make_team("Beta", "missing")
        with self.assertRaises(ValidationError):
            self.make_team("B" * 65, admin)
        with self.assertRaises(ValidationError):
            self.make_team("Beta", admin, description="d" * 129)
        self.make_team("Gamma", admin, description="d" * 128)

    def test_update_is_all_or_nothing(self):
        admin = self.make_user("admin")
        a = self.make_team("A", admin)
        self.make_team("B", admin)
        with self.assertRaises(ConflictError):
            self.call(self.teams.update_team, {"id": a, "team": {"description": "changed", "name": "B"}})
        self.assertEqual(self.call(self.teams.describe_team, {"id": a})["description"], "d")
        # renaming a team to its own name is allowed
        self.call(self.teams.update_team, {"id": a, "team": {"name": "A"}})
        with self.assertRaises(NotFoundError):
            self.call(self.teams.update_team, {"id": a, "team": {"admin": "missing"}})

    def test_add_remove_and_list_users(self):
        admin = self.make_user("admin")
        u1, u2 = self.make_user("u1"), self.make_user("u2")
        tid = self.make_team("Alpha", admin)

        self.call(self.teams.add_users_to_team, {"id": tid, "users": [u1, u2, u1]})
        self.call(self.teams.add_users_to_team, {"id": tid, "users": [u1]})  # already a member
        listed = json.loads(self.teams.list_team_users(json.dumps({"id": tid})))
        self.assertEqual([u["name"] for u in listed], ["admin", "u1", "u2"])
        self.assertEqual(set(listed[0]), {"id", "name", "display_name"})

        self.call(self.teams.remove_users_from_team, {"id": tid, "users": [u1]})
        listed = json.loads(self.teams.list_team_users(json.dumps({"id": tid})))
        self.assertEqual([u["name"] for u in listed], ["admin", "u2"])

        with self.assertRaises(ValidationError):  # u1 is no longer a member
            self.call(self.teams.remove_users_from_team, {"id": tid, "users": [u1]})
        with self.assertRaises(ConflictError):  # admin
            self.call(self.teams.remove_users_from_team, {"id": tid, "users": [admin]})
        with self.assertRaises(NotFoundError):
            self.call(self.teams.add_users_to_team, {"id": tid, "users": [u1, "missing"]})
        for bad in ([], "u1", [1], [""], None):
            with self.subTest(users=bad), self.assertRaises(ValidationError):
                self.call(self.teams.add_users_to_team, {"id": tid, "users": bad})

    def test_member_cap(self):
        admin = self.make_user("admin")
        tid = self.make_team("Alpha", admin)
        ids = [self.make_user(f"u{i}") for i in range(60)]
        self.call(self.teams.add_users_to_team, {"id": tid, "users": ids[:49]})  # 50 with admin
        with self.assertRaises(ConflictError):
            self.call(self.teams.add_users_to_team, {"id": tid, "users": [ids[49]]})
        with self.assertRaises(ValidationError):  # more than 50 in one request
            self.call(self.teams.add_users_to_team, {"id": tid, "users": ids[:51]})
        self.assertEqual(len(json.loads(self.teams.list_team_users(json.dumps({"id": tid})))), 50)
        # a failed add must not partially apply
        other = self.make_team("Beta", admin)
        self.call(self.teams.add_users_to_team, {"id": other, "users": ids[:49]})
        with self.assertRaises(ConflictError):
            self.call(self.teams.update_team, {"id": other, "team": {"admin": ids[55]}})

    def test_get_user_teams(self):
        admin, member = self.make_user("admin"), self.make_user("member")
        alpha = self.make_team("Alpha", admin)
        self.make_team("Beta", admin)
        self.call(self.teams.add_users_to_team, {"id": alpha, "users": [member]})
        teams = json.loads(self.users.get_user_teams(json.dumps({"id": member})))
        self.assertEqual([t["name"] for t in teams], ["Alpha"])
        teams = json.loads(self.users.get_user_teams(json.dumps({"id": admin})))
        self.assertEqual([t["name"] for t in teams], ["Alpha", "Beta"])
        self.call(self.teams.remove_users_from_team, {"id": alpha, "users": [member]})
        self.assertEqual(json.loads(self.users.get_user_teams(json.dumps({"id": member}))), [])


class BoardTests(PlannerTestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.make_user("admin", "Admin User")
        self.worker = self.make_user("worker", "Worker One")
        self.outsider = self.make_user("outsider")
        self.team = self.make_team("Alpha", self.admin)
        self.call(self.teams.add_users_to_team, {"id": self.team, "users": [self.worker]})

    def test_create_board_rules(self):
        board = self.make_board(self.team)
        self.assertTrue(board)
        with self.assertRaises(ConflictError):
            self.make_board(self.team)
        other_team = self.make_team("Beta", self.admin)
        self.make_board(other_team)  # same name, other team
        with self.assertRaises(NotFoundError):
            self.make_board("missing")
        with self.assertRaises(ValidationError):
            self.make_board(self.team, "n" * 65)
        with self.assertRaises(ValidationError):
            self.call(self.boards.create_board, {"name": "x", "description": "d" * 129, "team_id": self.team})
        with self.assertRaises(ValidationError):
            self.call(self.boards.create_board, {"name": "x", "team_id": self.team, "creation_time": "yesterday"})
        self.call(self.boards.create_board, {"name": "y", "team_id": self.team, "creation_time": "2026-01-02T10:00:00+05:30"})

    def test_task_rules(self):
        board = self.make_board(self.team)
        self.make_task(board, self.worker, "Task 1")
        with self.assertRaises(ConflictError):
            self.make_task(board, self.worker, "Task 1")
        with self.assertRaises(ValidationError):  # not in the team
            self.make_task(board, self.outsider, "Task 2")
        with self.assertRaises(NotFoundError):
            self.make_task(board, "missing", "Task 2")
        with self.assertRaises(NotFoundError):
            self.make_task("missing", self.worker, "Task 2")
        with self.assertRaises(ValidationError):
            self.make_task(board, self.worker, "t" * 65)
        with self.assertRaises(ValidationError):
            self.make_task(board, self.worker, "")
        with self.assertRaises(ValidationError):
            self.make_task(board, self.worker, "Task 3", description="d" * 129)
        self.make_task(board, self.worker, "t" * 64)
        other_board = self.make_board(self.team, "Sprint 2")
        self.make_task(other_board, self.worker, "Task 1")  # same title, other board

    def test_status_and_close(self):
        board = self.make_board(self.team)
        t1 = self.make_task(board, self.worker, "T1")
        t2 = self.make_task(board, self.admin, "T2")
        with self.assertRaises(ConflictError):
            self.call(self.boards.close_board, {"id": board})
        self.call(self.boards.update_task_status, {"id": t1, "status": "IN_PROGRESS"})
        self.call(self.boards.update_task_status, {"id": t1, "status": "COMPLETE"})
        with self.assertRaises(ConflictError):  # T2 still OPEN
            self.call(self.boards.close_board, {"id": board})
        for bad in ("DONE", "complete", "", None, 3):
            with self.subTest(status=bad), self.assertRaises(ValidationError):
                self.call(self.boards.update_task_status, {"id": t2, "status": bad})
        with self.assertRaises(NotFoundError):
            self.call(self.boards.update_task_status, {"id": "missing", "status": "OPEN"})

        self.call(self.boards.update_task_status, {"id": t2, "status": "COMPLETE"})
        self.call(self.boards.close_board, {"id": board})
        with self.assertRaises(ConflictError):  # already closed
            self.call(self.boards.close_board, {"id": board})
        with self.assertRaises(ConflictError):
            self.make_task(board, self.worker, "T3")
        with self.assertRaises(ConflictError):
            self.call(self.boards.update_task_status, {"id": t1, "status": "OPEN"})

    def test_empty_board_can_be_closed(self):
        board = self.make_board(self.team)
        self.call(self.boards.close_board, {"id": board})

    def test_list_boards_only_open(self):
        open_board = self.make_board(self.team, "Open one")
        closed = self.make_board(self.team, "Closed one")
        self.call(self.boards.close_board, {"id": closed})
        other_team = self.make_team("Beta", self.admin)
        self.make_board(other_team, "Elsewhere")
        listed = json.loads(self.boards.list_boards(json.dumps({"id": self.team})))
        self.assertEqual(listed, [{"id": open_board, "name": "Open one"}])
        with self.assertRaises(NotFoundError):
            self.boards.list_boards(json.dumps({"id": "missing"}))

    def test_export(self):
        board = self.make_board(self.team, "Release / Q1 *")
        t1 = self.make_task(board, self.worker, "Write docs")
        self.make_task(board, self.admin, "Ship it", description="Tag the release and publish. " * 3)
        self.call(self.boards.update_task_status, {"id": t1, "status": "COMPLETE"})
        result = self.call(self.boards.export_board, {"id": board})
        self.assertTrue(result["out_file"].endswith(".txt"))
        self.assertTrue(result["out_file"].startswith("release-q1_"))
        with open(os.path.join(self.out_dir, result["out_file"]), encoding="utf-8") as f:
            text = f.read()
        for expected in ("BOARD: Release / Q1 *", "Team        : Alpha", "50%", "(1 of 2 tasks complete)",
                         "== OPEN (1)", "== COMPLETE (1)", "[x] Write docs", "Worker One (@worker)", "WORKLOAD"):
            self.assertIn(expected, text)
        self.assertLessEqual(max(len(line) for line in text.splitlines()), 80)
        # exporting an empty and a closed board works too
        empty = self.make_board(self.team, "Empty")
        self.call(self.boards.close_board, {"id": empty})
        self.call(self.boards.export_board, {"id": empty})
        with self.assertRaises(NotFoundError):
            self.call(self.boards.export_board, {"id": "missing"})

    def test_export_unwritable_folder(self):
        board = self.make_board(self.team)
        open(self.out_dir, "w").close()  # a file where the folder should be
        with self.assertRaises(StorageError):
            self.call(self.boards.export_board, {"id": board})


class PersistenceTests(PlannerTestCase):
    def test_data_survives_restart(self):
        admin = self.make_user("admin")
        worker = self.make_user("worker")
        team = self.make_team("Alpha", admin)
        self.call(self.teams.add_users_to_team, {"id": team, "users": [worker]})
        board = self.make_board(team)
        task = self.make_task(board, worker)
        self.call(self.boards.update_task_status, {"id": task, "status": "COMPLETE"})
        self.call(self.boards.close_board, {"id": board})

        self.start()  # new process, same files

        self.assertEqual(len(json.loads(self.users.list_users())), 2)
        self.assertEqual(len(json.loads(self.teams.list_team_users(json.dumps({"id": team})))), 2)
        self.assertEqual(json.loads(self.boards.list_boards(json.dumps({"id": team}))), [])
        with self.assertRaises(ConflictError):
            self.call(self.boards.close_board, {"id": board})
        with self.assertRaises(ConflictError):
            self.make_user("admin")

    def test_ids_are_unique(self):
        ids = {self.make_user(f"u{i}") for i in range(200)}
        self.assertEqual(len(ids), 200)

    def test_corrupted_file_is_reported_and_not_overwritten(self):
        self.make_user("alice")
        path = os.path.join(self.db_dir, "users.json")
        for content in ("{broken", "[1, 2]", '{"a": 5}', "\xff\xfe"):
            with open(path, "w", encoding="latin-1") as f:
                f.write(content)
            self.start()
            with self.assertRaises(StorageError):
                self.make_user("bob")
            with self.assertRaises(StorageError):
                self.users.list_users()
            with open(path, encoding="latin-1") as f:
                self.assertEqual(f.read(), content)

    def test_missing_file_means_empty(self):
        self.assertEqual(self.users.list_users(), "[]")
        self.assertEqual(self.teams.list_teams(), "[]")

    def test_failed_write_keeps_memory_and_disk_in_step(self):
        uid = self.make_user("alice")
        users_path = os.path.join(self.db_dir, "users.json")
        os.mkdir(users_path + ".tmp")  # makes the temp file impossible to create
        with self.assertRaises(StorageError):
            self.call(self.users.update_user, {"id": uid, "user": {"display_name": "Changed"}})
        os.rmdir(users_path + ".tmp")
        self.assertEqual(self.call(self.users.describe_user, {"id": uid})["display_name"], "alice")


class ApiTests(PlannerTestCase):
    def start(self):
        self.api = PlannerApi(Store(self.db_dir), self.out_dir)

    def post(self, route, payload):
        status, body = self.api.call(route, "POST", json.dumps(payload).encode())
        return status, json.loads(body)

    def test_full_flow_over_api(self):
        status, user = self.post("users/create", {"name": "alice", "display_name": "Alice"})
        self.assertEqual(status, 201)
        status, team = self.post("teams/create", {"name": "Alpha", "description": "", "admin": user["id"]})
        self.assertEqual(status, 201)
        status, board = self.post("boards/create", {"name": "B", "description": "", "team_id": team["id"]})
        status, task = self.post("tasks/add", {"board_id": board["id"], "title": "T", "user_id": user["id"]})
        self.assertEqual(status, 201)
        self.assertEqual(self.post("tasks/update_status", {"id": task["id"], "status": "COMPLETE"}), (200, {}))
        self.assertEqual(self.post("boards/close", {"id": board["id"]}), (200, {}))
        status, body = self.api.call("users/list", "GET")
        self.assertEqual((status, len(json.loads(body))), (200, 1))

    def test_error_mapping(self):
        self.assertEqual(self.post("users/create", {})[0], 400)
        self.assertEqual(self.post("users/describe", {"id": "x"})[0], 404)
        self.post("users/create", {"name": "a", "display_name": "a"})
        self.assertEqual(self.post("users/create", {"name": "a", "display_name": "a"})[0], 409)
        self.assertEqual(self.api.call("users/create", "POST", b"{oops")[0], 400)
        self.assertEqual(self.api.call("users/create", "GET")[0], 405)
        self.assertEqual(self.api.call("users/list", "POST", b"{}")[0], 405)
        self.assertEqual(self.api.call("nope", "POST", b"{}")[0], 404)
        status, body = self.api.call("users/create", "POST", b"\xff\xfe")
        self.assertEqual(status, 400)

    def test_corrupted_storage_gives_500_without_paths(self):
        os.makedirs(self.db_dir, exist_ok=True)
        with open(os.path.join(self.db_dir, "users.json"), "w") as f:
            f.write("{broken")
        status, body = self.api.call("users/list", "GET")
        self.assertEqual(status, 500)
        self.assertNotIn(self.db_dir, body)


if __name__ == "__main__":
    unittest.main()
