import datetime
import decimal
import json

from rest_framework import renderers
from rest_framework.renderers import JSONRenderer
from rest_framework.utils.encoders import JSONEncoder as DRFJSONEncoder


class PlainTextRenderer(renderers.BaseRenderer):
    media_type = "text/plain"
    format = "txt"
    charset = "iso-8859-1"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data.encode(self.charset)


class ExtendedEncoder(DRFJSONEncoder):
    """
    DRF's encoder (UUID, lazy strings, timedelta, querysets, ...) with the
    project's choices for complex, Decimal (kept as string) and dates.
    Unknown types still raise TypeError instead of being silently str()-ed.
    """

    def default(self, obj):
        if isinstance(obj, complex):
            return [obj.real, obj.imag]
        if isinstance(obj, decimal.Decimal):
            return str(obj)
        if isinstance(obj, (datetime.date, datetime.datetime)):
            return obj.isoformat()
        # TODO : Detect models and encode string json as '{"id": 1238, "model": "users.User"}'
        return super().default(obj)


class ApiRenderer(JSONRenderer):
    """
    - paginated list   -> {objects, count, next[, facets]}
    - unpaginated list -> same shape, with next = null
    - anything else    -> data as is (objects, envelopes built by api_response
                          or the exception handler)
    """

    charset = "utf-8"
    pagination_object_label = "objects"
    pagination_count_label = "count"
    pagination_next_label = "next"
    pagination_keys = ("results", "count", "next")

    def is_paginated(self, data):
        return isinstance(data, dict) and all(key in data for key in self.pagination_keys)

    def is_unpaginated_list(self, data, renderer_context):
        view = (renderer_context or {}).get("view")
        return isinstance(data, list) and getattr(view, "action", None) == "list"

    def render(self, data, media_type=None, renderer_context=None):
        if self.is_paginated(data):
            data = {
                self.pagination_object_label: data["results"],
                self.pagination_count_label: data["count"],
                self.pagination_next_label: data["next"],
                **({"facets": data["facets"]} if data.get("facets") is not None else {}),
            }
        elif self.is_unpaginated_list(data, renderer_context):
            data = {
                self.pagination_object_label: data,
                self.pagination_count_label: len(data),
                self.pagination_next_label: None,
            }
        return json.dumps(data, cls=ExtendedEncoder)
