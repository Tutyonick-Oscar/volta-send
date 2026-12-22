from django.utils.translation import gettext as _
from rest_framework.decorators import action
from rest_framework.response import Response


class DynamicFiltersMethods:
    @classmethod
    def filter_number(cls, title, name, field_name=None, lookup_expr=None):
        return {
            "title": title,
            "name": name,
            "type": "number",
            "data": {"field_name": field_name or name, "lookup_expr": lookup_expr},
        }

    @classmethod
    def filter_select(
        cls,
        title,
        name,
        choices_class,
        is_multiple=False,
        field_name=None,
        lookup_expr=None,
        exclude = False,
    ):
        return {
            "title": title,
            "name": name,
            "type": "select_multiple" if is_multiple else "select",
            "data": {
                "choices": cls.build_select_choices(choices_class),
                "lookup_expr": lookup_expr,
                "field_name": field_name or name,
                "exclude": exclude,
            },
        }

    @classmethod
    def filter_bool(cls, title, name, field_name=None, lookup_expr=None):
        return {
            "title": title,
            "name": name,
            "type": "bool",
            "data": {"lookup_expr": lookup_expr, "field_name": field_name or name},
        }

    @classmethod
    def filter_form_value(
        cls,
        title,
        name,
        field_name=None,
        field_type=None,
        lookup_expr=None,
    ):
        if not field_type:
            field_type = "text"
        return {
            "title": title,
            "name": name,
            "type": "form_value",
            "data": {
                "field_type": field_type,
                "field_name": field_name or name,
                "lookup_expr": lookup_expr,
            },
        }

    @classmethod
    def filter_range(
        cls,
        title,
        name,
        min_=None,
        max_=None,
        step=None,
        lookup_expr=None,
    ):
        if not step:
            step = 1
        return {
            "title": title,
            "name": name,
            "type": "range",
            "data": {
                "min": min_,
                "max": max_,
                "step": step,
                "lookup_expr": lookup_expr or "range",
            },
        }

    @classmethod
    def filter_datetime_date(cls, title, name, lookup_expr=None):
        return {
            "title": title,
            "name": name,
            "type": "date",
            "data": {"field_name": name, "lookup_expr": lookup_expr or "datetime"},
        }

    @classmethod
    def filter_date(cls, title, name, lookup_expr=None):
        return {
            "title": title,
            "name": name,
            "type": "date",
            "data": {"field_name": name, "lookup_expr": lookup_expr or "date"},
        }

    @classmethod
    def filter_on_date(cls, title, field_name, name=None, lookup_expr=None):
        return {
            "title": title,
            "name": name or field_name,
            "type": "date",
            "data": {"field_name": name or field_name, "lookup_expr": lookup_expr},
        }

    @classmethod
    def filter_related(
        cls,
        title,
        field_name,
        related_field_name,
        nested_field_name=None,
        field_type=None,
        lookup_expr=None,
        name=None,
    ):
        if not field_type:
            field_type = "text"
        if not nested_field_name:
            field_name_ = f"{field_name}__{related_field_name}"
        else:
            field_name_ = f"{field_name}__{related_field_name}__{nested_field_name}"
        return {
            "title": title,
            "name": name or field_name_,
            "type": field_type,
            "data": {
                "field_name": field_name_,
                "field_type": field_type,
                "lookup_expr": lookup_expr,
            },
        }

    @classmethod
    def filter_json(
        cls,
        title,
        field_name,
        key,
        nested_key=None,
        key_type=None,
        lookup_expr=None,
        name=None,
    ):
        if not key_type:
            key_type = "text"
        if key_type not in [
            "int",
            "text",
            "bool",
        ]:
            raise ValueError(_(f"json field not support {key_type} lookup"))
        if not nested_key:
            field_name_ = f"{field_name}__{key}"
        else:
            field_name_ = f"{field_name}__{key}__{nested_key}"
        return {
            "title": title,
            "name": name or field_name_,
            "type": key_type,
            "data": {
                "field_name": field_name_,
                "field_type": key_type,
                "lookup_expr": lookup_expr,
            },
        }

    @classmethod
    def filter_no_model_field(cls, title, name, field_type, property, lookup_expr=None):
        return {
            "title": title,
            "name": name,
            "type": field_type,
            "data": {
                "field_name": name,
                "field_type": "no_model_field",
                "property": property,
                "lookup_expr": lookup_expr,
            },
        }

    @classmethod
    def filter_no_model_select(
        cls,
        title,
        name,
        choices_class,
        property,
        is_multiple=False,
        lookup_expr=None,
    ):
        return {
            "title": title,
            "name": name,
            "type": "no_model_multiple_select" if is_multiple else "no_model_select",
            "data": {
                "field_name": name,
                "choices": cls.build_select_choices(choices_class),
                "property": property,
                "field_type": "no_model_select",
                "lookup_expr": lookup_expr,
            },
        }
    
    @classmethod
    def filter_date_range(cls, field_name, is_datetime=True):

        return [
            {
                "title": "From Date",
                "name": "from_date",
                "type": "date",
                "data": {
                    "field_name": field_name,
                    "lookup_expr": "date__gte" if is_datetime else "gte",
                },
            },
            {
                "title": "To Date",
                "name": "to_date",
                "type": "date",
                "data": {
                    "field_name": field_name,
                    "lookup_expr": "date__lte" if is_datetime else "lte",
                },
            },
        ]

    @classmethod
    def build_select_choices(cls, select_choices):
        choices = []
        for choice in select_choices:
            choices.append({"value": choice.value, "title": choice.label})
        return choices

    @action(detail=False)
    def filtering_data(self, request):
        """Objects filtering data action returns the filters and ordering
        columns data for a given list in a viewset. We must inherit
        ``LookupModelView`` class in our viewset and configure
        *filterset_metadata*. The filterset_metadata must contain a list of
        dictionaries containing *title*, *name*, *type*, *data*, *range*.

        .. warning::
            This configuration will conflict with filterset_fields configuration and custom filter configurations.
            Please be carefull using both of them.
        """

        from .filter_backend import flatten_filterset_metadata

        # flattened local copy: the view attribute is shared by every request
        filterset_metadata = flatten_filterset_metadata(getattr(self, "filterset_metadata", None))
        if not filterset_metadata:
            filterset_metadata = []

            # We populate filterset fields if filterset_metadata is empty
            filterset_fields = getattr(self, "filterset_fields", [])
            for filter_key in filterset_fields:
                filterset_metadata.append(
                    {
                        "title": filter_key.replace("_", " ").capitalize(),
                        "name": filter_key,
                        "type": "form_value",
                        "data": {"field_type": "text"},
                    },
                )

        # We add the created_at filter
        date_filter_details = self.filter_datetime_date(
            title=_("Creation date"),
            name="created_at",
            lookup_expr="date",
        )

        if date_filter_details not in filterset_metadata:
            filterset_metadata.append(date_filter_details)

        filtering_data = {
            "filters": filterset_metadata,
            "ordering": getattr(self, "ordering_fields", None),
        }
        return Response(filtering_data)
