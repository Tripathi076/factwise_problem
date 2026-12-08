import json
import logging
import os
import re

from project_board_base import ProjectBoardBase

from .errors import ConflictError, StorageError, ValidationError
from .export import render_board
from .validation import (
    MAX_DESCRIPTION,
    MAX_NAME,
    get_id,
    get_text,
    get_timestamp,
    parse_request,
    utc_now,
)

logger = logging.getLogger(__name__)

TASK_STATUSES = ("OPEN", "IN_PROGRESS", "COMPLETE")


class BoardService(ProjectBoardBase):
    def __init__(self, store, out_dir):
        self.store = store
        self.out_dir = out_dir

    def _board_tasks(self, board_id):
        return [t for t in self.store.tasks.all() if t["board_id"] == board_id]

    def create_board(self, request: str):
        data = parse_request(request)
        name = get_text(data, "name", MAX_NAME)
        description = get_text(data, "description", MAX_DESCRIPTION, required=False)
        team = self.store.teams.get(get_id(data, "team_id"))
        creation_time = get_timestamp(data, "creation_time")
        for board in self.store.boards.all():
            if board["team_id"] == team["id"] and board["name"] == name:
                raise ConflictError(f"Team already has a board named '{name}'")
        board = self.store.boards.add(
            {
                "name": name,
                "description": description,
                "team_id": team["id"],
                "status": "OPEN",
                "creation_time": creation_time,
                "end_time": None,
            }
        )
        return json.dumps({"id": board["id"]})

    def close_board(self, request: str) -> str:
        board = self.store.boards.get(get_id(parse_request(request)))
        if board["status"] == "CLOSED":
            raise ConflictError("Board is already closed")
        pending = [t for t in self._board_tasks(board["id"]) if t["status"] != "COMPLETE"]
        if pending:
            raise ConflictError(f"Board has {len(pending)} task(s) that are not COMPLETE")
        board["status"] = "CLOSED"
        board["end_time"] = utc_now()
        self.store.boards.save()
        return "{}"

    def add_task(self, request: str) -> str:
        # The base docstring has no board reference, so "board_id" is required.
        data = parse_request(request)
        title = get_text(data, "title", MAX_NAME)
        description = get_text(data, "description", MAX_DESCRIPTION, required=False)
        board = self.store.boards.get(get_id(data, "board_id"))
        user = self.store.users.get(get_id(data, "user_id"))
        creation_time = get_timestamp(data, "creation_time")

        if board["status"] != "OPEN":
            raise ConflictError("Tasks can only be added to an OPEN board")
        if user["id"] not in self.store.teams.get(board["team_id"])["members"]:
            raise ValidationError("Task can only be assigned to a member of the board's team")
        if any(t["title"] == title for t in self._board_tasks(board["id"])):
            raise ConflictError(f"Board already has a task titled '{title}'")

        task = self.store.tasks.add(
            {
                "board_id": board["id"],
                "title": title,
                "description": description,
                "user_id": user["id"],
                "status": "OPEN",
                "creation_time": creation_time,
            }
        )
        return json.dumps({"id": task["id"]})

    def update_task_status(self, request: str):
        data = parse_request(request)
        task = self.store.tasks.get(get_id(data))
        status = get_text(data, "status", MAX_NAME)
        if status not in TASK_STATUSES:
            raise ValidationError(f"'status' must be one of {', '.join(TASK_STATUSES)}")
        if self.store.boards.get(task["board_id"])["status"] != "OPEN":
            raise ConflictError("Tasks of a closed board cannot be changed")
        task["status"] = status
        self.store.tasks.save()
        return "{}"

    def list_boards(self, request: str) -> str:
        team = self.store.teams.get(get_id(parse_request(request)))
        return json.dumps(
            [
                {"id": b["id"], "name": b["name"]}
                for b in self.store.boards.all()
                if b["team_id"] == team["id"] and b["status"] == "OPEN"
            ]
        )

    def export_board(self, request: str) -> str:
        board = self.store.boards.get(get_id(parse_request(request)))
        team = self.store.teams.get(board["team_id"])
        tasks = self._board_tasks(board["id"])
        users = {t["user_id"]: self.store.users.get(t["user_id"]) for t in tasks}

        text = render_board(board, team, tasks, users, utc_now())
        slug = re.sub(r"[^a-z0-9]+", "-", board["name"].lower()).strip("-")[:40] or "board"
        file_name = f"{slug}_{board['id'][:8]}.txt"
        try:
            os.makedirs(self.out_dir, exist_ok=True)
            with open(os.path.join(self.out_dir, file_name), "w", encoding="utf-8") as f:
                f.write(text)
        except OSError as exc:
            logger.error("Cannot write export %s: %s", file_name, exc)
            raise StorageError("Could not write the board export") from exc
        return json.dumps({"out_file": file_name})
