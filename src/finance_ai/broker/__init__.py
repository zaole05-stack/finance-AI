"""Broker-neutrale Schicht: Schnittstelle, Order-Journal, Abgleich, Abschaltung.

In den stündlichen Lauf hängt sie `finance_ai.pilot` ein.

- `api`: Schnittstelle `Broker` und ihre Typen
- `fake`: Schein-Broker für Tests
- `ibkr`: Interactive Brokers, nur Paper-Konto
- `journal`: jede Order höchstens einmal zum Broker
- `abgleich`: Bestände beim Broker gegen die aus dem Journal
- `abschaltung`: keine Käufe mehr ab −25 % zur Einzahlung
"""

from finance_ai.broker.api import (
    Broker,
    BrokerError,
    BrokerOrder,
    NotProvable,
    NotSent,
    OrderStatus,
    OutcomeUnknown,
)
from finance_ai.broker.fake import FakeBroker

__all__ = [
    "Broker", "BrokerError", "BrokerOrder", "FakeBroker", "NotProvable", "NotSent", "OrderStatus",
    "OutcomeUnknown",
]
