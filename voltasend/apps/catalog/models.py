"""Reference data: countries, currencies, mobile money operators and corridors.

Adding a country is data plus an adapter class, not a schema change. ``adapter_path``
and ``settlement_provider`` hold dotted paths resolved by a registry at runtime, which
is how the adapter interfaces plug into the engine.
"""
import auto_prefetch
from django.db import models
from django.db.models import F, Q

from voltasend.apps.core.models import SoftDeleteModel, unique_alive


class Country(SoftDeleteModel):
    code = models.CharField(max_length=2, primary_key=True)  # ISO 3166-1 alpha-2
    name = models.CharField(max_length=100)
    calling_code = models.CharField(max_length=4)  # e.g. "243"
    is_active = models.BooleanField(default=True)

    class Meta(SoftDeleteModel.Meta):
        verbose_name_plural = "countries"

    def __str__(self):
        return self.code


class Currency(SoftDeleteModel):
    code = models.CharField(max_length=3, primary_key=True)  # ISO 4217
    name = models.CharField(max_length=60)
    # Digits after the decimal point: 0 for BIF, 2 for USD and CDF.
    minor_unit_exponent = models.PositiveSmallIntegerField()
    is_active = models.BooleanField(default=True)

    class Meta(SoftDeleteModel.Meta):
        verbose_name_plural = "currencies"

    def __str__(self):
        return self.code


class Operator(SoftDeleteModel):
    """A mobile money operator in one country (M-Pesa DRC, Airtel Money DRC, Lumicash...)."""

    code = models.CharField(max_length=32, primary_key=True)  # e.g. "mpesa_cd"
    country = auto_prefetch.ForeignKey(Country, on_delete=models.PROTECT, related_name="operators")
    name = models.CharField(max_length=80)
    currencies = models.ManyToManyField(Currency, related_name="operators")
    # Hint for operator detection from the MSISDN. Number portability can make it wrong,
    # so treat it as a hint and confirm with the operator when possible.
    msisdn_prefixes = models.JSONField(default=list, blank=True)
    # Dotted path to the FiatRailAdapter implementation.
    adapter_path = models.CharField(max_length=200)
    supports_collect = models.BooleanField(default=True)
    supports_payout = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.code


class Corridor(SoftDeleteModel):
    """A directed pair of countries served by the transfer engine."""

    source_country = auto_prefetch.ForeignKey(Country, on_delete=models.PROTECT, related_name="outgoing_corridors")
    dest_country = auto_prefetch.ForeignKey(Country, on_delete=models.PROTECT, related_name="incoming_corridors")
    # Dotted path to the SettlementProvider that issues invoices and pays out at the destination.
    settlement_provider = models.CharField(max_length=200)
    is_active = models.BooleanField(default=True)

    class Meta(SoftDeleteModel.Meta):
        constraints = [
            unique_alive("source_country", "dest_country", name="uniq_corridor_pair"),
            models.CheckConstraint(
                condition=~Q(source_country=F("dest_country")), name="corridor_distinct_countries"
            ),
        ]

    def __str__(self):
        return f"{self.source_country_id}->{self.dest_country_id}"
