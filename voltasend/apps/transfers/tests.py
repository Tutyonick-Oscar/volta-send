from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from voltasend.apps.catalog.models import Corridor, Country, Currency
from voltasend.apps.core.enums import TransferKind
from voltasend.apps.quotes.models import Quote

from .models import Transfer, TransferEvent
from .services import InvalidTransition, StaleTransition, transition_transfer
from .state import ALLOWED_TRANSITIONS, TERMINAL_STATES, TransferState


class TransitionTableTests(TestCase):
    def test_terminal_states_have_no_exits(self):
        for state in TERMINAL_STATES:
            self.assertEqual(ALLOWED_TRANSITIONS[state], frozenset())

    def test_every_state_is_in_the_table(self):
        self.assertEqual({s.value for s in ALLOWED_TRANSITIONS}, set(TransferState.values))


class TransitionServiceTests(TestCase):
    def setUp(self):
        cd, bi = Country.objects.create(code="CD", name="DRC", calling_code="243"), Country.objects.create(code="BI", name="Burundi", calling_code="257")
        Currency.objects.create(code="CDF", name="Congolese franc", minor_unit_exponent=2)
        Currency.objects.create(code="BIF", name="Burundian franc", minor_unit_exponent=0)
        corridor = Corridor.objects.create(source_country=cd, dest_country=bi, settlement_provider="x.y.Z")
        quote = Quote.objects.create(
            kind=TransferKind.CORRIDOR, corridor=corridor, source_unit="CDF", source_amount=100000, dest_unit="BIF",
            dest_amount=100000, amount_msat=500000, fee_unit="CDF", expires_at=timezone.now() + timedelta(minutes=5),
        )
        self.transfer = Transfer.objects.create(
            kind=TransferKind.CORRIDOR, corridor=corridor, quote=quote, idempotency_key="t-1",
            source_unit="CDF", source_amount=100000, dest_unit="BIF", dest_amount=100000, amount_msat=500000, fee_unit="CDF",
        )

    def move(self, expected, to):
        return transition_transfer(self.transfer.id, expected_state=expected, to_state=to, actor="test")

    def test_happy_path_writes_events_and_bumps_version(self):
        self.move("created", "awaiting_funds")
        self.move("awaiting_funds", "funds_secured")
        self.move("funds_secured", "paying_out")
        done = self.move("paying_out", "completed")
        self.assertEqual(done.state, "completed")
        self.assertEqual(done.version, 4)
        self.assertIsNotNone(done.completed_at)
        self.assertEqual(TransferEvent.objects.filter(transfer=done).count(), 4)

    def test_illegal_transition_is_rejected(self):
        with self.assertRaises(InvalidTransition):
            self.move("created", "completed")

    def test_second_worker_loses_the_race(self):
        self.move("created", "awaiting_funds")
        with self.assertRaises(StaleTransition):
            self.move("created", "awaiting_funds")
        self.assertEqual(TransferEvent.objects.count(), 1)
