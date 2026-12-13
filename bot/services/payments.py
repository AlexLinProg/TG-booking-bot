"""Заготовка под онлайн-оплату.

Пока что нет возможности проверить оплату на живом магазине, поэтому не включено: PAYMENTS_ENABLED=false
и провайдера нет. Когда появится, достаточно написать класс от PaymentProvider (юкасса, Telegram Payments и тп)
и вернуть его из get_provider, место в потоке записи уже есть (handlers/booking.py, после создания записи).
"""
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum

log = logging.getLogger(__name__)


class PaymentStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"


@dataclass
class Invoice:
    payment_id: str
    url: str


class PaymentProvider(ABC):
    @abstractmethod
    async def create_invoice(self, booking_id: int, amount: int, description: str) -> Invoice: ...

    @abstractmethod
    async def get_status(self, payment_id: str) -> PaymentStatus: ...


class NotConnectedProvider(PaymentProvider):
    async def create_invoice(self, booking_id: int, amount: int, description: str) -> Invoice:
        raise NotImplementedError("оплата пока не подключена")

    async def get_status(self, payment_id: str) -> PaymentStatus:
        raise NotImplementedError("оплата пока не подключена")


def get_provider(enabled: bool) -> PaymentProvider | None:
    if not enabled:
        return None
    log.warning("PAYMENTS_ENABLED=true, но провайдер оплаты ещё не подключен")
    return NotConnectedProvider()
