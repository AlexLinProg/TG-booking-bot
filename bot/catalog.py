"""Всё про бизнес (направления, услуги, мастера, графики) лежит в yaml, тут только загрузка и проверка."""
import re
from datetime import time
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
OFF_VALUES = {"", "off", "выходной", "-"}
# всё время в конфиге кратно 5 минутам, на этом держится защита от двойной записи (см. services/booking.py)
GRID_MIN = 5


def parse_range(value: str) -> tuple[time, time]:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*", value)
    if not m:
        raise ValueError(f"не понял интервал '{value}', нужно вида 10:00-20:00")
    h1, m1, h2, m2 = map(int, m.groups())
    start, end = time(h1, m1), time(h2, m2)
    if start >= end:
        raise ValueError(f"в интервале '{value}' начало позже конца")
    if m1 % GRID_MIN or m2 % GRID_MIN:
        raise ValueError(f"минуты в '{value}' должны быть кратны {GRID_MIN}")
    return start, end


class FormField(BaseModel):
    key: str
    label: str
    required: bool = True
    pattern: str | None = None
    hint: str | None = None

    @field_validator("pattern")
    @classmethod
    def _check_pattern(cls, v):
        if v:
            re.compile(v)
        return v


class Service(BaseModel):
    id: str
    title: str
    price: int
    duration: int
    form: list[FormField] = []

    @field_validator("duration")
    @classmethod
    def _check_duration(cls, v):
        if v <= 0 or v % GRID_MIN:
            raise ValueError(f"длительность должна быть больше нуля и кратна {GRID_MIN} минутам")
        return v


class Master(BaseModel):
    id: str
    name: str
    about: str = ""
    schedule: dict[str, str | None]
    break_time: str | None = Field(None, alias="break")

    @field_validator("schedule", mode="before")
    @classmethod
    def _off_to_none(cls, v):
        # yaml превращает голое off в False, считаем это выходным
        if isinstance(v, dict):
            return {k: (None if val is False else val) for k, val in v.items()}
        return v

    @field_validator("schedule")
    @classmethod
    def _check_schedule(cls, v):
        for day, value in v.items():
            if day not in DAYS:
                raise ValueError(f"неизвестный день '{day}', нужно одно из {', '.join(DAYS)}")
            if value is not None and str(value).strip().lower() not in OFF_VALUES:
                parse_range(str(value))
        return v

    @field_validator("break_time")
    @classmethod
    def _check_break(cls, v):
        if v:
            parse_range(v)
        return v

    def hours(self, weekday: int) -> tuple[time, time] | None:
        value = self.schedule.get(DAYS[weekday])
        if value is None or str(value).strip().lower() in OFF_VALUES:
            return None
        return parse_range(str(value))

    def break_range(self) -> tuple[time, time] | None:
        return parse_range(self.break_time) if self.break_time else None


class Direction(BaseModel):
    id: str
    title: str
    auto_confirm: bool = False
    address: str = ""
    phone: str = ""
    map_url: str = ""
    about: str = ""
    form: list[FormField] = []
    services: list[Service]
    masters: list[Master]

    def service(self, service_id: str) -> Service | None:
        return next((s for s in self.services if s.id == service_id), None)

    def master(self, master_id: str) -> Master | None:
        return next((m for m in self.masters if m.id == master_id), None)

    def form_for(self, service: Service) -> list[FormField]:
        return [*self.form, *service.form]


class Rules(BaseModel):
    slot_step: int = 30
    days_ahead: int = 14
    change_hours: int = 3

    @field_validator("slot_step")
    @classmethod
    def _check_step(cls, v):
        if v <= 0 or v % GRID_MIN:
            raise ValueError(f"шаг записи должен быть кратен {GRID_MIN} минутам")
        return v


class Catalog(BaseModel):
    business_name: str = "Запись"
    rules: Rules = Rules()
    directions: list[Direction]

    @model_validator(mode="after")
    def _check_ids(self):
        seen_dirs, seen_masters = set(), set()
        for d in self.directions:
            if d.id in seen_dirs:
                raise ValueError(f"направление '{d.id}' повторяется")
            seen_dirs.add(d.id)
            if len({s.id for s in d.services}) != len(d.services):
                raise ValueError(f"в направлении '{d.id}' повторяются id услуг")
            for m in d.masters:
                if m.id in seen_masters:
                    raise ValueError(f"мастер '{m.id}' встречается дважды, id мастеров должны быть уникальны")
                seen_masters.add(m.id)
        if not self.directions:
            raise ValueError("нет ни одного направления")
        return self

    def direction(self, direction_id: str) -> Direction | None:
        return next((d for d in self.directions if d.id == direction_id), None)

    def find_master(self, master_id: str) -> tuple[Direction, Master] | tuple[None, None]:
        for d in self.directions:
            m = d.master(master_id)
            if m:
                return d, m
        return None, None


def load_catalog(path: str | Path) -> Catalog:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return Catalog.model_validate(data)
