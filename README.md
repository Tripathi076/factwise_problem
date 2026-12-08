# Team Project Planner

A small backend for managing users, teams, project boards and tasks. The three
base classes supplied with the assignment (`UserBase`, `TeamBase`,
`ProjectBoardBase`) are implemented in full, exposed over a JSON HTTP API with
Django, and persisted in JSON files under `db/`.

## Technologies

- Python 3.9+ (developed on 3.12)
- Django 4.2+ for the HTTP layer only (routing and request/response handling)
- Standard library for everything else: `json`, `uuid`, `os`, `textwrap`, `unittest`

## Architecture

```
user_base.py, team_base.py, project_board_base.py   original interfaces (unchanged)
config/        Django project: settings.py, urls.py
planner/
  users.py     UserService(UserBase)
  teams.py     TeamService(TeamBase)
  boards.py    BoardService(ProjectBoardBase): boards, tasks, export
  export.py    builds the text view of a board
  validation.py  request parsing and field checks shared by the services
  storage.py   Collection (one JSON file) and Store (the four collections)
  errors.py    ValidationError, NotFoundError, ConflictError, StorageError
  api.py       route table, error-to-status mapping, call serialisation
  views.py, urls.py   thin Django wrappers around api.py
  tests.py     unit tests
db/            JSON data files (created at runtime)
out/           exported board files
```

The services contain all business rules and know nothing about HTTP. They take
and return JSON strings exactly as the base classes describe, so they can be
used directly from Python as well as through the API. `api.py` has no Django
imports either, which keeps the whole request path testable without a server;
`views.py` is a four-line adapter.

## Installation and running

```
pip install -r requirements.txt
python manage.py runserver
```

The API is then available at `http://127.0.0.1:8000/api/<route>`.

Run the tests (they do not need a running server):

```
python manage.py test
# or, without Django installed:
python -m unittest planner.tests
```

## API

Every endpoint takes the JSON body described in the matching base class
docstring. All endpoints use `POST`, except the two that take no input
(`users/list`, `teams/list`), which use `GET`.

| Route | Method in base class | Success |
|---|---|---|
| `users/create` | `create_user` | 201 `{"id"}` |
| `users/list` (GET) | `list_users` | 200 list |
| `users/describe` | `describe_user` | 200 |
| `users/update` | `update_user` | 200 `{}` |
| `users/teams` | `get_user_teams` | 200 list |
| `teams/create` | `create_team` | 201 `{"id"}` |
| `teams/list` (GET) | `list_teams` | 200 list |
| `teams/describe` | `describe_team` | 200 |
| `teams/update` | `update_team` | 200 `{}` |
| `teams/add_users` | `add_users_to_team` | 200 `{}` |
| `teams/remove_users` | `remove_users_from_team` | 200 `{}` |
| `teams/users` | `list_team_users` | 200 list |
| `boards/create` | `create_board` | 201 `{"id"}` |
| `boards/close` | `close_board` | 200 `{}` |
| `boards/list` | `list_boards` | 200 list of open boards |
| `boards/export` | `export_board` | 200 `{"out_file"}` |
| `tasks/add` | `add_task` | 201 `{"id"}` |
| `tasks/update_status` | `update_task_status` | 200 `{}` |

Errors are returned as `{"error": "<message>"}` with status 400 (invalid
input), 404 (unknown id), 409 (conflict with current state, e.g. duplicate name
or closing a board with unfinished tasks), 405 (wrong HTTP method) or 500
(storage failure or unexpected error).

### Example

```
$ curl -X POST localhost:8000/api/users/create \
    -d '{"name": "asha", "display_name": "Asha Rao"}'
{"id": "9f1c0b7e5d3a4c2e8b6a1d4f7e2c9a30"}

$ curl -X POST localhost:8000/api/teams/create \
    -d '{"name": "Alpha", "description": "Core team", "admin": "9f1c0b7e5d3a4c2e8b6a1d4f7e2c9a30"}'
{"id": "3b8d..."}

$ curl -X POST localhost:8000/api/boards/create \
    -d '{"name": "Sprint 1", "description": "First sprint", "team_id": "3b8d..."}'
{"id": "c41a..."}

$ curl -X POST localhost:8000/api/tasks/add \
    -d '{"board_id": "c41a...", "title": "Design schema", "description": "", "user_id": "9f1c..."}'
{"id": "7e02..."}

$ curl -X POST localhost:8000/api/boards/close -d '{"id": "c41a..."}'
{"error": "Board has 1 task(s) that are not COMPLETE"}      # HTTP 409

$ curl -X POST localhost:8000/api/tasks/update_status -d '{"id": "7e02...", "status": "COMPLETE"}'
{}
$ curl -X POST localhost:8000/api/boards/close -d '{"id": "c41a..."}'
{}
$ curl -X POST localhost:8000/api/boards/export -d '{"id": "c41a..."}'
{"out_file": "sprint-1_c41a0d2e.txt"}
```

The export is written to `out/` and looks like this:

```
+----------------------------------------------------------------------------+
| BOARD: Sprint 1                                                            |
+----------------------------------------------------------------------------+
Team        : Alpha
Status      : OPEN
Created     : 2026-12-08T11:01:55+00:00
Description : First sprint of the planner
Progress    : [#########---------------------] 33% (1 of 3 tasks complete)

== OPEN (1) ==================================================================
 [ ] Write README
       Assigned to : Asha Rao (@asha)
       Created     : 2026-12-08T11:01:55+00:00

== IN_PROGRESS (1) ===========================================================
 [~] Implement API
       Assigned to : Vikram Shah (@vik)
...
== WORKLOAD ==================================================================
   Assignee                          Open  In prog.    Done
   Asha Rao                             1         0       1
   Vikram Shah                          0         1       0
```

## Storage

Each entity type has its own file in `db/`: `users.json`, `teams.json`,
`boards.json`, `tasks.json`. A file holds a single object `{id: record}`.

- Relationships are stored once, by id. A team keeps the list of member ids, a
  board keeps its `team_id`, a task keeps its `board_id` and `user_id`. Names
  are looked up when needed, so nothing is duplicated and renaming a user or
  team cannot leave stale copies.
- Ids are random UUIDs, re-drawn if one ever collides with an existing key.
- A collection is read from disk on first use and kept in memory afterwards,
  so reads and uniqueness checks do not touch the disk. Every change rewrites
  the file through a temporary file followed by `os.replace`, so a crash never
  leaves a half-written file.
- If a write fails, the in-memory copy is discarded and reloaded on next use,
  so memory and disk cannot drift apart.
- A missing file is treated as empty data. An unreadable or malformed file
  raises `StorageError` and is never overwritten.
- Every operation touches at most one file, so there are no multi-file writes
  that could be left half done.

Limitations: the storage is meant for a single server process. `api.py`
serialises calls with a lock, which makes it safe for Django's threaded
development server, but running several worker processes against the same `db/`
folder is not supported. Each write rewrites the whole collection file; this
is fine for thousands of records (2,000 user creations take about two seconds
including a disk sync on each) but a real database would be the next step for
larger data.

## Validation and error handling

`validation.py` provides the checks used by every service: the request must
be a JSON object; required fields must be present, non-null, strings and
non-empty after trimming; length limits are applied; id lists must be
non-empty lists of strings; timestamps must be ISO 8601. Failures raise
`ValidationError`. Unknown ids raise `NotFoundError`, and state conflicts
(duplicates, closed boards, full teams) raise `ConflictError`. Every operation
validates everything before changing anything, so a rejected request has no
partial effect. Unexpected exceptions are logged and returned as a generic 500
without internal details such as file paths.

## Assumptions and design decisions

- **Team admin.** The admin is automatically a member of the team and cannot be
  removed until another admin is set. Setting a new admin through
  `update_team` adds that user to the team if needed.
- **`add_task` needs `board_id`.** The base docstring does not say which board
  a task belongs to, so `board_id` is a required field. The assignee (`user_id`)
  must be a member of the board's team.
- **Task status changes.** Any of `OPEN`, `IN_PROGRESS`, `COMPLETE` can be set
  at any time, including reopening a completed task. Tasks of a closed board
  cannot be changed, because that would break the rule that a closed board has
  only completed tasks.
- **Closing.** A board with no tasks can be closed. Closing an already closed
  board is a conflict.
- **Team size.** The cap of 50 includes the admin. Adding a user who is already
  a member is ignored. Removing a user who is not a member is an error. A single
  request may list at most 50 users.
- **Uniqueness** is exact and case sensitive after trimming whitespace: `Alice`
  and `alice` are different user names. Board names are unique per team across
  open and closed boards; task titles are unique per board.
- **Timestamps.** `creation_time` is set by the server for users and teams. For
  boards and tasks the client may send one (ISO 8601, as in the base docstring);
  if it is missing the server uses the current time. All values are stored in UTC.
  `end_time` is set when a board is closed.
- **Display name limit.** `create_user` allows 64 characters and `update_user`
  allows 128 in the base docstrings. 64 is used for both so a user cannot be
  updated into a state that creation would have rejected.
- **Response shapes.** The documented shapes are kept. Additions: `list_users`,
  `list_teams`, `describe_team` and `get_user_teams` also return `id`.
  `describe_user` returns `display_name` instead of `description`, because
  users have no description field. Operations with no documented return value
  return `{}`.
- **Team members and tasks.** Removing a user from a team does not touch tasks
  already assigned to them; they stay on the board.
- **Export file name.** `<board-name-slug>_<first 8 chars of id>.txt`, so boards
  with similar names do not collide. Exporting the same board again overwrites
  its previous export.
- **No authentication.** The assignment does not mention it, so the API is open.
  Django's CSRF middleware is not enabled because the API is JSON-only and
  there are no browser sessions.
