from django.db import models

MSAT_UNIT = "MSAT"  # unit code used wherever a column can hold fiat or Lightning amounts


class TransferKind(models.TextChoices):
    CORRIDOR = "corridor", "Cross-border corridor transfer"
    ADDRESS_RECEIVE = "address_receive", "Payment received on a voltasend Lightning address"
    SELL_SATS = "sell_sats", "Sell sats, receive mobile money"
    BUY_SATS = "buy_sats", "Pay mobile money, receive sats"
