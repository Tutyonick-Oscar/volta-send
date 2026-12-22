from django.utils.translation import gettext_lazy as _
from rest_framework import serializers


class DynamicFieldsModelSerializerMixin(serializers.ModelSerializer):
    """
    Lets the caller restrict the serialized fields:
      - in code: Serializer(obj, fields=[...]) or Serializer(obj, omit=[...])
      - from the client: ?fields=a,b and/or ?omit=c (top-level serializer only)
    """

    def __init__(self, *args, **kwargs):
        fields = kwargs.pop("fields", None)
        omit = kwargs.pop("omit", None)

        super().__init__(*args, **kwargs)

        if fields is None and omit is None:
            fields, omit = self._fields_from_request()

        if fields:
            for field_name in set(self.fields) - set(fields):
                self.fields.pop(field_name)
        for field_name in omit or ():
            self.fields.pop(field_name, None)

    def _fields_from_request(self):
        # nested serializers have no context at init time and get no query filtering
        request = self.context.get("request") if hasattr(self, "_context") else None
        if request is None or request.method != "GET":
            return None, None

        def split(param):
            value = request.query_params.get(param)
            return [v.strip() for v in value.split(",") if v.strip()] if value else None

        return split("fields"), split("omit")