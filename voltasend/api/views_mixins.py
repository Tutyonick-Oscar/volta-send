import logging

from django.core.cache import cache
from rest_framework.exceptions import Throttled
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.apps import apps
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework import status,serializers

from voltasend.api.responses import api_response, build_envelope, is_envelope
from voltasend.apps.core.exceptions.mixins import BadRequestAPIException

from voltasend.apps.core.filters.filter_methods import DynamicFiltersMethods

logger = logging.getLogger(__name__)



class ApiResponseWriteMixin:
    """
    Wraps successful POST/PUT/PATCH/DELETE responses in the standard envelope
    (see voltasend.api.responses). GET responses are left untouched (lists are
    shaped by ApiRenderer, retrieves return the object), errors are wrapped by
    the global exception handler. 204 becomes 200 so the envelope has a body.

    Per-view messages: success_messages = {"<action>": "..."}.
    """

    write_methods = ("POST", "PUT", "PATCH", "DELETE")
    default_success_messages = {
        "create": gettext_lazy("Created successfully"),
        "update": gettext_lazy("Updated successfully"),
        "partial_update": gettext_lazy("Updated successfully"),
        "destroy": gettext_lazy("Deleted successfully"),
    }
    success_messages = {}

    def get_success_message(self):
        action_name = getattr(self, "action", None)
        messages = {**self.default_success_messages, **self.success_messages}
        return str(messages.get(action_name, ""))

    def finalize_response(self, request, response, *args, **kwargs):
        if (
            request.method in self.write_methods
            and isinstance(response, Response)
            and status.is_success(response.status_code)
            and not is_envelope(response.data)
        ):
            response.data = build_envelope(data=response.data, message=self.get_success_message())
            if response.status_code == status.HTTP_204_NO_CONTENT:
                response.status_code = status.HTTP_200_OK
        return super().finalize_response(request, response, *args, **kwargs)


class PaginatedListMixin:
    """Paginates and serializes a queryset from a custom @action."""

    def paginated(self, queryset, serializer_class):
        context = self.get_serializer_context()
        page = self.paginate_queryset(queryset)
        if page is not None:
            return self.get_paginated_response(serializer_class(page, many=True, context=context).data)
        return Response(serializer_class(queryset, many=True, context=context).data)


class SoftDeleteApiViewMixin:
    """DELETE marks the object as deleted (``deleted_at``); the row stays in the database.

    Models built on ``core.models.SoftDeleteModel`` already soft delete on ``delete()``;
    this mixin only makes the intent explicit on the view.
    """

    def perform_destroy(self, instance):
        instance.delete()


class ServiceViewMixin:
    """
    Delegates writes to the service layer, keeping views declarative.

    Set any of these to a callable (wrap with staticmethod):
      create_service(*, user, **validated_data) -> instance
      update_service(*, <service_instance_kwarg>=instance, user, **validated_data) -> instance
      destroy_service(*, <service_instance_kwarg>=instance, user) -> None

    The response of create/update is rendered with `read_serializer_class`
    (falls back to `detail_serializer_class`, then `serializer_class`), so the
    write serializers only validate input.
    """

    create_service = None
    update_service = None
    destroy_service = None
    service_instance_kwarg = "instance"
    read_serializer_class = None

    def get_read_serializer_class(self):
        return (
            self.read_serializer_class
            or getattr(self, "detail_serializer_class", None)
            or self.serializer_class
        )

    def get_read_serializer(self, instance):
        return self.get_read_serializer_class()(instance, context=self.get_serializer_context())

    def create(self, request, *args, **kwargs):
        if self.create_service is None:
            return super().create(request, *args, **kwargs)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = self.create_service(user=request.user, **serializer.validated_data)
        return Response(self.get_read_serializer(instance).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        if self.update_service is None:
            return super().update(request, *args, **kwargs)
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        instance = self.update_service(
            **{self.service_instance_kwarg: instance},
            user=request.user,
            **serializer.validated_data,
        )
        return Response(self.get_read_serializer(instance).data)

    def perform_destroy(self, instance):
        if self.destroy_service is None:
            return super().perform_destroy(instance)
        self.destroy_service(**{self.service_instance_kwarg: instance}, user=self.request.user)


class DynamicFilterApiViewMixin(DynamicFiltersMethods):
    ordering_fields = ["created_at", "id"]
    filterset_metadata = []


class ChoicesSelectApiViewMixin:
    selecting_data_limit = 200

    @action(detail=False,methods=['get'])
    def selecting_data(self, request):
        
        choices = {}

        model_class = self.get_serializer_class().Meta.model 

        for field in model_class._meta.fields:
            if field.choices:
                choices[field.name] = [
                    {"value": value, "display": display}
                    for value, display in field.choices
                ]         
        
        serializer_class = (
            getattr(self, "create_serializer_class", None) or self.get_serializer_class()
        )
        serializer = serializer_class(context=self.get_serializer_context())

        for field_name, field in serializer.fields.items():
            if isinstance(field, serializers.PrimaryKeyRelatedField) and field.queryset is not None:
                queryset = field.queryset
                display_field = getattr(queryset.model, "foreign_display_field", None)
                if display_field:
                    choices[field_name] = [
                        {"value": instance.pk, "display": getattr(instance, display_field)}
                        for instance in queryset[: self.selecting_data_limit]
                    ]

        return Response(choices, status=status.HTTP_200_OK)

           
        
class MultipleSerializerAPIMixin:
    serializer_class = None
    detail_serializer_class = None
    create_serializer_class = None
    update_serializer_class = None
    list_serializer_class = None

    def get_serializer_class(self):
        if not hasattr(self, "action"):
            return super().get_serializer_class()
        # Handling the two names of serializers (detail and details)
        if hasattr(self, "details_serializer_class"):
            self.detail_serializer_class = self.details_serializer_class

        if self.action == "retrieve" and self.detail_serializer_class is not None:
            return self.detail_serializer_class
        elif (
            self.action in ["update", "partial_update"]
            and self.update_serializer_class is not None
        ):
            return self.update_serializer_class
        elif self.action == "create" and self.create_serializer_class is not None:
            return self.create_serializer_class
        elif self.action == "list":
            if (
                str(self.request.query_params.get("full_object", None)).lower()
                == "true"
            ):
                return (
                    self.detail_serializer_class
                    or self.list_serializer_class
                    or self.serializer_class
                )

            return self.list_serializer_class or self.serializer_class

        return super().get_serializer_class()
    
    

class PinRateLimitMixin:
    """
    Mixin for limiting pin code verification attemps.
    """
    max_attempts = 4
    lockout_duration = 1800  # 30 min in secconds
    attempt_reset_duration = 60  # Reset the counter after one min without trying.

    def get_cache_keys(self, request):
        # use user id if authenticated, otherwise use IP address for rate limiting
        identifier = request.user.id if request.user.is_authenticated else request.META.get('REMOTE_ADDR')
        return f"pin_fail_{identifier}", f"pin_lock_{identifier}"

    def check_rate_limit(self, request):
        fail_key, lock_key = self.get_cache_keys(request)

        # 1. Check if the user is locked out
        if cache.get(lock_key):
            raise Throttled(detail=_("To many failed attempts, Try again later."))

        return fail_key, lock_key

    def register_failed_attempt(self, fail_key, lock_key):
        # 2. Increment the failed attempts counter
        attempts = cache.get(fail_key, 0) + 1
        
        if attempts >= self.max_attempts:
            # 3. Lock the user out and reset the failed attempts counter
            cache.set(lock_key, True, self.lockout_duration)
            cache.delete(fail_key) # Optionnel : nettoyer le compteur
            raise Throttled(detail=_("To many failed attempts. You are locked out for 30 minutes."))
        
        cache.set(fail_key, attempts, self.attempt_reset_duration)
        return attempts

    def reset_attempts(self, fail_key):
        cache.delete(fail_key)    
