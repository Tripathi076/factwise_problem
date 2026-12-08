from functools import lru_cache

from django.conf import settings
from django.http import HttpResponse

from .api import PlannerApi
from .storage import Store


@lru_cache(maxsize=1)
def get_api():
    return PlannerApi(Store(settings.DB_DIR), settings.OUT_DIR)


def dispatch(request, route):
    status, body = get_api().call(route, request.method, request.body)
    return HttpResponse(body, status=status, content_type="application/json")
