from aiogram.filters.callback_data import CallbackData

NOOP = "noop"


class SvcCb(CallbackData, prefix="svc"):
    id: str


class MasterCb(CallbackData, prefix="mst"):
    id: str


class BackCb(CallbackData, prefix="back"):
    to: str


class DayCb(CallbackData, prefix="day"):
    d: str  # YYYYMMDD


class TimeCb(CallbackData, prefix="tm"):
    t: str  # HHMM
