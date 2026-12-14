from pathlib import Path

import pytest

from bot.catalog import Catalog, load_catalog
from bot.config import ConfigError, Settings, check_settings

ROOT = Path(__file__).resolve().parent.parent


def settings(**kw):
    return Settings(_env_file=None, **kw)


def test_demo_catalog_loads():
    catalog = load_catalog(ROOT / "config" / "business.yaml")
    assert len(catalog.directions) >= 3
    assert all(len(d.masters) >= 2 for d in catalog.directions)


def test_no_token_is_clear_error():
    with pytest.raises(ConfigError, match="BOT_TOKEN"):
        check_settings(settings(bot_token="", ADMIN_IDS="1"))
    with pytest.raises(ConfigError, match="BOT_TOKEN"):
        check_settings(settings(bot_token="your_token_here", ADMIN_IDS="1"))


def test_admins_and_tz():
    s = settings(bot_token="123:abc", ADMIN_IDS="111, 222;333", TZ="Asia/Yekaterinburg")
    check_settings(s)
    assert s.admin_ids == {111, 222, 333}
    assert str(s.tz) == "Asia/Yekaterinburg"
    with pytest.raises(ConfigError, match="ADMIN_IDS"):
        check_settings(settings(bot_token="123:abc", ADMIN_IDS=""))
    with pytest.raises(ConfigError, match="TZ"):
        check_settings(settings(bot_token="123:abc", ADMIN_IDS="1", TZ="Mars/Base"))


def test_catalog_errors():
    base = {"directions": [{"id": "x", "title": "X", "services": [{"id": "s", "title": "S", "price": 1,
                                                                    "duration": 30}],
                            "masters": [{"id": "m", "name": "M", "schedule": {"mon": "10:00-18:00"}}]}]}
    Catalog.model_validate(base)
    bad_time = {**base}
    bad_time["directions"] = [{**base["directions"][0],
                               "masters": [{"id": "m", "name": "M", "schedule": {"mon": "18:00-10:00"}}]}]
    with pytest.raises(ValueError):
        Catalog.model_validate(bad_time)
    dup = {"directions": [base["directions"][0], {**base["directions"][0], "id": "y"}]}
    with pytest.raises(ValueError, match="дважды"):
        Catalog.model_validate(dup)


def test_dispatcher_builds(catalog):
    from bot.app import build_dispatcher
    dp = build_dispatcher(settings(bot_token="123:abc", ADMIN_IDS="1"), catalog, svc=None)
    assert dp["catalog"] is catalog
