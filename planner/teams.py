import json

from team_base import TeamBase

from .errors import ConflictError, ValidationError
from .validation import (
    MAX_DESCRIPTION,
    MAX_NAME,
    get_changes,
    get_id,
    get_id_list,
    get_text,
    parse_request,
    utc_now,
)

MAX_TEAM_USERS = 50


class TeamService(TeamBase):
    def __init__(self, store):
        self.store = store

    def _check_name_free(self, name, ignore_id=None):
        for team in self.store.teams.all():
            if team["name"] == name and team["id"] != ignore_id:
                raise ConflictError(f"Team name '{name}' is already taken")

    @staticmethod
    def _summary(team):
        return {
            "id": team["id"],
            "name": team["name"],
            "description": team["description"],
            "creation_time": team["creation_time"],
            "admin": team["admin"],
        }

    def create_team(self, request: str) -> str:
        data = parse_request(request)
        name = get_text(data, "name", MAX_NAME)
        description = get_text(data, "description", MAX_DESCRIPTION, required=False)
        admin = self.store.users.get(get_id(data, "admin"))
        self._check_name_free(name)
        # The admin is always a member of the team.
        team = self.store.teams.add(
            {
                "name": name,
                "description": description,
                "admin": admin["id"],
                "creation_time": utc_now(),
                "members": [admin["id"]],
            }
        )
        return json.dumps({"id": team["id"]})

    def list_teams(self) -> str:
        return json.dumps([self._summary(t) for t in self.store.teams.all()])

    def describe_team(self, request: str) -> str:
        team = self.store.teams.get(get_id(parse_request(request)))
        return json.dumps(self._summary(team))

    def update_team(self, request: str) -> str:
        data = parse_request(request)
        team = self.store.teams.get(get_id(data))
        changes = get_changes(data, "team", ("name", "description", "admin"))

        # Validate everything first so a bad field leaves the team untouched.
        name = description = admin = None
        if "name" in changes:
            name = get_text(changes, "name", MAX_NAME)
            self._check_name_free(name, ignore_id=team["id"])
        if "description" in changes:
            description = get_text(changes, "description", MAX_DESCRIPTION, required=False)
        if "admin" in changes:
            admin = self.store.users.get(get_id(changes, "admin"))["id"]
            if admin not in team["members"] and len(team["members"]) >= MAX_TEAM_USERS:
                raise ConflictError(f"A team can have at most {MAX_TEAM_USERS} users")

        if name is not None:
            team["name"] = name
        if description is not None:
            team["description"] = description
        if admin is not None:
            team["admin"] = admin
            if admin not in team["members"]:
                team["members"].append(admin)
        self.store.teams.save()
        return "{}"

    def add_users_to_team(self, request: str):
        data = parse_request(request)
        team = self.store.teams.get(get_id(data))
        user_ids = get_id_list(data, "users", MAX_TEAM_USERS)
        for user_id in user_ids:
            self.store.users.get(user_id)

        new_ids = [u for u in user_ids if u not in team["members"]]
        if len(team["members"]) + len(new_ids) > MAX_TEAM_USERS:
            raise ConflictError(f"A team can have at most {MAX_TEAM_USERS} users")
        if new_ids:
            team["members"].extend(new_ids)
            self.store.teams.save()
        return "{}"

    def remove_users_from_team(self, request: str):
        data = parse_request(request)
        team = self.store.teams.get(get_id(data))
        user_ids = get_id_list(data, "users", MAX_TEAM_USERS)

        not_members = [u for u in user_ids if u not in team["members"]]
        if not_members:
            raise ValidationError(f"Not members of the team: {', '.join(not_members)}")
        if team["admin"] in user_ids:
            raise ConflictError("The team admin cannot be removed; assign another admin first")
        team["members"] = [u for u in team["members"] if u not in user_ids]
        self.store.teams.save()
        return "{}"

    def list_team_users(self, request: str):
        team = self.store.teams.get(get_id(parse_request(request)))
        users = (self.store.users.get(user_id) for user_id in team["members"])
        return json.dumps(
            [
                {"id": u["id"], "name": u["name"], "display_name": u["display_name"]}
                for u in users
            ]
        )
