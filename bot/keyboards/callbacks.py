from aiogram.filters.callback_data import CallbackData

NOOP = "noop"


class DirCb(CallbackData, prefix="dir"):
    id: str


class SvcCb(CallbackData, prefix="svc"):
    id: str


class MasterCb(CallbackData, prefix="mst"):
    id: str  # "any" = любой свободный


class BackCb(CallbackData, prefix="back"):
    to: str


class DayCb(CallbackData, prefix="day"):
    d: str  # YYYYMMDD


class TimeCb(CallbackData, prefix="tm"):
    t: str  # HHMM


class SummaryCb(CallbackData, prefix="sum"):
    action: str  # ok / edit / cancel / time / form / show / move


class MyCb(CallbackData, prefix="my"):
    action: str  # list / open / cancel / cancel_yes / move
    id: int = 0


class DecisionCb(CallbackData, prefix="dec"):
    action: str  # ok / no
    id: int


class AdminCb(CallbackData, prefix="adm"):
    view: str  # menu / today / tomorrow / week / pending / filter / close / export


class FilterCb(CallbackData, prefix="flt"):
    dir: str = ""
    master: str = ""
    done: bool = False


class CloseCb(CallbackData, prefix="cls"):
    master: str = ""
    d: str = ""
    t: str = ""  # HHMM, "close" / "open" для всего дня


class ExportCb(CallbackData, prefix="exp"):
    period: str
