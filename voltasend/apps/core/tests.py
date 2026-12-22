from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from voltasend.apps.catalog.models import Corridor, Country, Operator
from voltasend.apps.pricing.models import RateSource


def make_country(code="CD"):
    return Country.objects.create(code=code, name=code, calling_code="243")


def make_operator(code, country):
    return Operator.objects.create(code=code, country=country, name=code, adapter_path="x")


class SoftDeleteModelTests(TestCase):
    def test_delete_keeps_the_row(self):
        country = make_country()
        self.assertEqual(country.delete(), (1, {"catalog.Country": 1}))

        self.assertTrue(country.is_deleted)
        self.assertFalse(Country.objects.filter(pk="CD").exists())
        self.assertIsNotNone(Country.all_objects.get(pk="CD").deleted_at)

    def test_delete_twice_keeps_first_timestamp(self):
        country = make_country()
        country.delete()
        first = country.deleted_at
        self.assertEqual(country.delete(), (0, {"catalog.Country": 0}))
        self.assertEqual(Country.all_objects.get(pk="CD").deleted_at, first)

    def test_restore(self):
        country = make_country()
        country.delete()
        country.restore()
        self.assertTrue(Country.objects.filter(pk="CD").exists())

    def test_updated_at_moves_on_delete(self):
        source = RateSource.objects.create(code="src", name="src", kind=RateSource.Kind.MANUAL)
        before = source.updated_at
        source.delete()
        self.assertGreater(RateSource.all_objects.get(pk=source.pk).updated_at, before)


class SoftDeleteQuerySetTests(TestCase):
    def setUp(self):
        for code in ("AA", "BB", "CC"):
            make_country(code)

    def test_queryset_delete_is_a_single_update(self):
        with self.assertNumQueries(1):
            result = Country.objects.filter(code__in=["AA", "BB"]).delete()
        self.assertEqual(result, (2, {"catalog.Country": 2}))
        self.assertEqual(Country.all_objects.count(), 3)
        self.assertEqual(list(Country.objects.values_list("code", flat=True)), ["CC"])

    def test_alive_and_deleted(self):
        Country.objects.filter(code="AA").delete()
        self.assertEqual(Country.all_objects.alive().count(), 2)
        self.assertEqual(list(Country.all_objects.deleted().values_list("code", flat=True)), ["AA"])

    def test_queryset_restore(self):
        Country.objects.all().delete()
        self.assertEqual(Country.all_objects.restore(), 3)
        self.assertEqual(Country.objects.count(), 3)

    def test_sliced_delete_refused(self):
        with self.assertRaises(TypeError):
            Country.objects.all()[:1].delete()


class SoftDeleteRelationTests(TestCase):
    def test_foreign_key_to_deleted_object_still_resolves(self):
        country = make_country()
        make_operator("op", country)
        country.delete()
        self.assertEqual(Operator.objects.get(pk="op").country.code, "CD")

    def test_reverse_relation_hides_deleted_children(self):
        country = make_country()
        make_operator("a", country)
        make_operator("b", country).delete()
        self.assertEqual([o.code for o in country.operators.all()], ["a"])

    def test_auto_prefetch_still_batches(self):
        for i in range(3):
            make_operator(f"op{i}", make_country(f"C{i}"))
        ops = list(Operator.objects.all())
        with self.assertNumQueries(1):
            [o.country.name for o in ops]


class UniqueAliveTests(TestCase):
    def setUp(self):
        self.cd, self.ke = make_country("CD"), make_country("KE")

    def make_corridor(self):
        return Corridor.objects.create(source_country=self.ke, dest_country=self.cd, settlement_provider="x")

    def test_value_reusable_after_soft_delete(self):
        self.make_corridor().delete()
        self.make_corridor()  # no IntegrityError
        self.assertEqual(Corridor.all_objects.count(), 2)
        self.assertEqual(Corridor.objects.count(), 1)

    def test_live_duplicate_still_refused(self):
        self.make_corridor()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_corridor()

    def test_validation_sees_live_duplicates_only(self):
        first = self.make_corridor()
        duplicate = Corridor(source_country=self.ke, dest_country=self.cd, settlement_provider="x")
        with self.assertRaises(ValidationError):
            duplicate.validate_constraints()
        first.delete()
        duplicate.validate_constraints()  # the deleted row no longer counts
