import pytest

from bot.catalog import FormField
from bot.services.validation import normalize_phone, validate_field, validate_name
from tests.conftest import PHONE

NUM = PHONE[2:]  # без +7


@pytest.mark.parametrize("raw", [
    "+7 " + NUM,
    "8" + NUM,
    "8 (" + NUM[:3] + ") " + NUM[3:6] + " " + NUM[6:8] + " " + NUM[8:],
    "7" + NUM,
    NUM,
])
def test_phone_ok(raw):
    assert normalize_phone(raw) == PHONE


def test_phone_foreign():
    assert normalize_phone("+380501234567") == "+380501234567"


@pytest.mark.parametrize("raw", ["", "123", "привет", "+7 999 12", "8999123456789012", "+89991234567",
                                 "1234567890", "phone: 8" + NUM])
def test_phone_bad(raw):
    assert normalize_phone(raw) is None


def test_name():
    assert validate_name("  Анна   Мария ") == "Анна Мария"
    assert validate_name("Jean-Luc") == "Jean-Luc"
    assert validate_name("А") is None
    assert validate_name("123") is None
    assert validate_name("x" * 60) is None


def test_required_field():
    f = FormField(key="car", label="Марка и модель")
    assert validate_field(f, "Kia Rio") == ("Kia Rio", None)
    value, error = validate_field(f, "   ")
    assert value is None and "обязательное" in error


def test_optional_field_can_be_empty():
    f = FormField(key="note", label="Комментарий", required=False)
    assert validate_field(f, "") == (None, None)


def test_pattern_field():
    f = FormField(key="year", label="Год", pattern=r"(19|20)\d{2}", hint="Например 2016")
    assert validate_field(f, "2016") == ("2016", None)
    assert validate_field(f, "16") == (None, "Например 2016")
    assert validate_field(f, "20161") == (None, "Например 2016")


def test_form_for_joins_direction_and_service(catalog):
    d = catalog.direction("auto")
    keys = [f.key for f in d.form_for(d.service("oil"))]
    assert keys == ["car", "year", "note"]
