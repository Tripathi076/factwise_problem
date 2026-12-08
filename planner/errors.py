class PlannerError(Exception):
    """Base class for every error the planner raises on purpose.

    `status` is the HTTP status the API layer reports for it.
    """

    status = 400


class ValidationError(PlannerError):
    status = 400


class NotFoundError(PlannerError):
    status = 404


class ConflictError(PlannerError):
    """The request is well formed but clashes with the current state."""

    status = 409


class StorageError(PlannerError):
    status = 500
