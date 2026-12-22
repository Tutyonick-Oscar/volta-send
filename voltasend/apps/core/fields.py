from django.core.validators import RegexValidator
from django.db import models

msisdn_validator = RegexValidator(
    r"^[1-9][0-9]{7,14}$",
    "MSISDN must be digits only, in international format without '+' (E.164), e.g. 243812345678.",
)


class MsisdnField(models.CharField):
    """Phone number stored normalized: digits only, country code first, no '+'.

    Normalize user input (0812..., +243812...) before assigning; the field only validates.
    """

    default_validators = [msisdn_validator]

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("max_length", 15)
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        if kwargs.get("max_length") == 15:
            del kwargs["max_length"]
        return name, path, args, kwargs
