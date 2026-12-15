import re

from bot.catalog import FormField

NAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё\s\-']{1,49}$")


def normalize_phone(raw: str) -> str | None:
    """Приводит телефон к виду +7XXXXXXXXXX. Если не похоже на телефон, возвращает None."""
    if not raw:
        return None
    raw = raw.strip()
    if re.search(r"[^\d\s()+\-.]", raw):
        return None
    plus = raw.startswith("+")
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits[0] in "78" and not (plus and digits[0] == "8"):
        return "+7" + digits[1:]
    if len(digits) == 10 and digits[0] == "9" and not plus:
        return "+7" + digits
    if plus and digits[0] == "8" and len(digits) == 11:
        return None  # частая опечатка: +8 вместо +7 или 8, лучше переспросить
    if plus and 10 <= len(digits) <= 15:
        return "+" + digits
    return None


def validate_name(raw: str) -> str | None:
    name = " ".join((raw or "").split())
    return name if NAME_RE.match(name) else None


def validate_field(field: FormField, raw: str | None) -> tuple[str | None, str | None]:
    """(значение, ошибка). Для необязательного поля пустой ответ это нормально."""
    value = (raw or "").strip()
    if not value:
        return (None, None) if not field.required else (None, f"Поле «{field.label}» обязательное")
    if len(value) > 200:
        return None, "Слишком длинно, сократите пожалуйста"
    if field.pattern and not re.fullmatch(field.pattern, value):
        return None, field.hint or f"Не похоже на «{field.label}», попробуйте ещё раз"
    return value, None
