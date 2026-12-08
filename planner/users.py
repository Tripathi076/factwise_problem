import json

from user_base import UserBase

from .errors import ConflictError, ValidationError
from .validation import MAX_NAME, get_changes, get_id, get_text, parse_request, utc_now


class UserService(UserBase):
    def __init__(self, store):
        self.store = store

    def create_user(self, request: str) -> str:
        data = parse_request(request)
        name = get_text(data, "name", MAX_NAME)
        display_name = get_text(data, "display_name", MAX_NAME)
        if any(u["name"] == name for u in self.store.users.all()):
            raise ConflictError(f"User name '{name}' is already taken")
        user = self.store.users.add(
            {"name": name, "display_name": display_name, "creation_time": utc_now()}
        )
        return json.dumps({"id": user["id"]})

    def list_users(self) -> str:
        return json.dumps(
            [
                {
                    "id": u["id"],
                    "name": u["name"],
                    "display_name": u["display_name"],
                    "creation_time": u["creation_time"],
                }
                for u in self.store.users.all()
            ]
        )

    def describe_user(self, request: str) -> str:
        user = self.store.users.get(get_id(parse_request(request)))
        return json.dumps(
            {
                "name": user["name"],
                "display_name": user["display_name"],
                "creation_time": user["creation_time"],
            }
        )

    def update_user(self, request: str) -> str:
        data = parse_request(request)
        user = self.store.users.get(get_id(data))
        changes = get_changes(data, "user", ("name", "display_name"))
        if "name" in changes and get_text(changes, "name", MAX_NAME) != user["name"]:
            raise ValidationError("User name cannot be updated")
        if "display_name" in changes:
            user["display_name"] = get_text(changes, "display_name", MAX_NAME)
            self.store.users.save()
        return "{}"

    def get_user_teams(self, request: str) -> str:
        user = self.store.users.get(get_id(parse_request(request)))
        return json.dumps(
            [
                {
                    "id": t["id"],
                    "name": t["name"],
                    "description": t["description"],
                    "creation_time": t["creation_time"],
                }
                for t in self.store.teams.all()
                if user["id"] in t["members"]
            ]
        )
