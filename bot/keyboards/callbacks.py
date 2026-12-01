from aiogram.filters.callback_data import CallbackData


class SvcCb(CallbackData, prefix="svc"):
    id: str


class MasterCb(CallbackData, prefix="mst"):
    id: str


class BackCb(CallbackData, prefix="back"):
    to: str
