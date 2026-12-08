import json
import logging
import threading

from .boards import BoardService
from .errors import PlannerError
from .teams import TeamService
from .users import UserService

logger = logging.getLogger(__name__)


class PlannerApi:
    """Maps routes to service methods and turns results and errors into
    (http_status, json_string). It holds no Django code so it can be tested
    on its own.

    Calls are serialised with a lock: the file storage is only safe for a
    single process handling one operation at a time.
    """

    def __init__(self, store, out_dir):
        users = UserService(store)
        teams = TeamService(store)
        boards = BoardService(store, out_dir)
        self._lock = threading.Lock()
        # route -> (handler, http method, success status)
        self._routes = {
            "users/create": (users.create_user, "POST", 201),
            "users/list": (users.list_users, "GET", 200),
            "users/describe": (users.describe_user, "POST", 200),
            "users/update": (users.update_user, "POST", 200),
            "users/teams": (users.get_user_teams, "POST", 200),
            "teams/create": (teams.create_team, "POST", 201),
            "teams/list": (teams.list_teams, "GET", 200),
            "teams/describe": (teams.describe_team, "POST", 200),
            "teams/update": (teams.update_team, "POST", 200),
            "teams/add_users": (teams.add_users_to_team, "POST", 200),
            "teams/remove_users": (teams.remove_users_from_team, "POST", 200),
            "teams/users": (teams.list_team_users, "POST", 200),
            "boards/create": (boards.create_board, "POST", 201),
            "boards/close": (boards.close_board, "POST", 200),
            "boards/list": (boards.list_boards, "POST", 200),
            "boards/export": (boards.export_board, "POST", 200),
            "tasks/add": (boards.add_task, "POST", 201),
            "tasks/update_status": (boards.update_task_status, "POST", 200),
        }

    def call(self, route, http_method, body=b""):
        entry = self._routes.get(route.strip("/"))
        if entry is None:
            return 404, _error("Unknown endpoint")
        handler, method, success_status = entry
        if http_method != method:
            return 405, _error(f"Use {method} for this endpoint")
        try:
            with self._lock:
                result = handler(body) if method == "POST" else handler()
            return success_status, result
        except PlannerError as exc:
            return exc.status, _error(str(exc))
        except Exception:
            logger.exception("Unexpected error in %s", route)
            return 500, _error("Internal server error")


def _error(message):
    return json.dumps({"error": message})
