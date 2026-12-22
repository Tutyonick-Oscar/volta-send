import logging
from collections import OrderedDict

import django_filters.rest_framework as filters
from django import forms
from django.conf import settings

logger = logging.getLogger(__name__)


def flatten_filterset_metadata(metadata):
    """filter_date_range() returns a list of filters: flatten it, without mutating the input."""
    flat = []
    for item in metadata or ():
        if isinstance(item, (list, tuple)):
            flat.extend(item)
        else:
            flat.append(item)
    return flat


class IntFilter(filters.Filter):
    field_class = forms.IntegerField


class DynamicDjangoFilterBackend(filters.DjangoFilterBackend):
    TYPE_MAPPING = {
        "date": filters.DateFilter,
        "bool": filters.BooleanFilter,
        "autocomplete": filters.CharFilter,
        "form_value": filters.CharFilter,
        "select": filters.ChoiceFilter,
        "no_model_select": filters.ChoiceFilter,
        "select_multiple": filters.MultipleChoiceFilter,
        "no_model_multiple_select": filters.MultipleChoiceFilter,
        "range": filters.RangeFilter,
        "number": filters.NumberFilter,
        "text": filters.CharFilter,
        "int": IntFilter,
    }

    def get_filterset_class(self, view, queryset=None):
        try:
            # Prepare the Dynamic filterset class
            class DynamicFilterSet(filters.FilterSet):
                base_filters = OrderedDict()
                declared_filters = OrderedDict()

                class Meta:
                    model = queryset.model
                    fields = []

            # Retrieve the model fields for further checks.
            # Note: if a field name that doesn't exist in the model is passed to the filterset class,
            # filtering may not work properly for the entire view set
            model_fields = queryset.model._meta.fields
            model_field_names = [field.name for field in model_fields]

            # We populate filterset fields in the Dynamic filterset meta fields
            filterset_fields = getattr(view, "filterset_fields", [])

            for field_name in filterset_fields:
                if field_name in model_field_names:
                    DynamicFilterSet.Meta.fields.append(field_name)

                    index = model_field_names.index(field_name)
                    field = model_fields[index]

                    # Add the field to the declared_filters
                    filter_type = field.__class__.__name__.replace("Field", "Filter")
                    try:
                        filter_class = getattr(filters, filter_type)
                    except AttributeError:
                        filter_class = filters.CharFilter

                    DynamicFilterSet.base_filters[field_name] = filter_class(
                        field_name=field_name,
                    )
                    if field.choices:
                        DynamicFilterSet.base_filters[field_name] = (
                            filters.ChoiceFilter(
                                field_name=field_name,
                                choices=field.choices,
                            )
                        )

            # We populate the Dynamic filterset base_filters attribute from filterset_metadata
            # flattened local copy: the view attribute is shared by every request
            filterset_metadata = flatten_filterset_metadata(
                getattr(view, "filterset_metadata", [])
            )

            for metadata in filterset_metadata:
                mapped_field = self.TYPE_MAPPING.get(metadata["type"])
                data = metadata.get("data", {})

                # Find the field name
                field_name = data.get("field_name", metadata["name"])
                if field_name in model_field_names:
                    DynamicFilterSet.Meta.fields.append(field_name)

                # Find the right lookup expression
                lookup_expr = data.get("lookup_expr")

                # get the field type
                field_type = data.get("field_type", None)

                if metadata["type"] in ("select", "select_multiple"):
                    choices = metadata["data"].get("choices", [])
                    DynamicFilterSet.declared_filters[metadata["name"]] = mapped_field(
                        field_name=field_name,
                        choices=[list(choice.values()) for choice in choices],
                        exclude = data.get("exclude",False),
                    )
                elif field_type is not None and field_type == "no_model_select":
                    choices = metadata["data"].get("choices", [])
                    DynamicFilterSet.declared_filters[metadata["name"]] = mapped_field(
                        choices=[list(choice.values()) for choice in choices],
                        method=f"filter_{field_name}",
                    )

                    def dynamic_function(self, queryset, name, value):
                        property = data["property"]
                        obj_ids = [
                            obj.pk
                            for obj in queryset.all()
                            if getattr(obj, property)() == value
                        ]
                        if len(obj_ids) > 0:
                            return queryset.filter(pk__in=obj_ids)
                        return queryset.none()

                    setattr(DynamicFilterSet, f"filter_{field_name}", dynamic_function)

                elif field_type is not None and field_type == "no_model_field":
                    DynamicFilterSet.declared_filters[metadata["name"]] = mapped_field(
                        field_name=field_name,
                        lookup_expr=lookup_expr,
                        method=f"filter_{field_name}",
                    )

                    def dynamic_function(self, queryset, name, value):
                        property = data["property"]
                        obj_ids = [
                            obj.pk
                            for obj in queryset.all()
                            if getattr(obj, property)() == value
                        ]
                        if len(obj_ids) > 0:
                            return queryset.filter(pk__in=obj_ids)
                        return queryset.none()

                    setattr(DynamicFilterSet, f"filter_{field_name}", dynamic_function)
                else:
                    DynamicFilterSet.declared_filters[metadata["name"]] = mapped_field(
                        field_name=field_name,
                        lookup_expr=lookup_expr,
                    )

                # Merge base_filters with declared filters
                DynamicFilterSet.base_filters.update(DynamicFilterSet.declared_filters)

            # We set the dynamic filterset class to the view
            view.filterset_class = DynamicFilterSet


            # Then we call the super class logics
            return super().get_filterset_class(view, queryset=queryset)
        except Exception:
            logger.exception("Dynamic filterset build failed for %s", type(view).__name__)
            if settings.DEBUG:
                raise
