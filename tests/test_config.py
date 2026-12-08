"""Config validation: bundled configs stay valid, broken ones fail loudly."""

from __future__ import annotations

import copy
import json
from datetime import time
from pathlib import Path

import pytest

from core.bot import Settings
from core.config import ShopConfig, load_config

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIGS_DIR = PROJECT_ROOT / "configs"
BUNDLED_CONFIGS = sorted(CONFIGS_DIR.glob("*.json"))


def write_config(tmp_path: Path, data: object) -> Path:
    path = tmp_path / "shop.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.mark.parametrize("path", BUNDLED_CONFIGS, ids=lambda path: path.name)
def test_bundled_configs_are_valid(path: Path) -> None:
    config = load_config(path)

    assert config.services
    assert config.menu
    assert len(config.texts.weekdays) == 7


def test_optional_settings_have_safe_defaults(
    tmp_path: Path,
    config_template: dict,
) -> None:
    data = copy.deepcopy(config_template)
    del data["booking"]
    del data["schedule"]["slot_step_minutes"]
    del data["schedule"]["days_ahead"]
    del data["schedule"]["min_lead_minutes"]

    config = load_config(write_config(tmp_path, data))

    assert config.booking.auto_confirm is False
    assert config.booking.pending_ttl_minutes is None
    assert config.schedule.slot_step_minutes == 30
    assert config.schedule.days_ahead == 14
    assert config.schedule.min_lead_minutes == 0


def test_schedule_parses_times(tmp_path: Path, config_template: dict) -> None:
    config = load_config(write_config(tmp_path, config_template))

    monday = config.schedule.week["mon"]
    assert monday.open == time(10, 0)
    assert monday.close == time(22, 0)


def test_missing_file_exits_with_readable_error(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        load_config(tmp_path / "nope.json")

    assert "Config file not found" in str(excinfo.value)


def test_invalid_json_exits_with_readable_error(tmp_path: Path) -> None:
    path = tmp_path / "shop.json"
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(SystemExit) as excinfo:
        load_config(path)

    assert "not valid JSON" in str(excinfo.value)


def test_unknown_keys_are_rejected(tmp_path: Path, config_template: dict) -> None:
    data = copy.deepcopy(config_template)
    data["shop"]["slogan"] = "typo"

    with pytest.raises(SystemExit) as excinfo:
        load_config(write_config(tmp_path, data))

    assert "Config file is invalid" in str(excinfo.value)
    assert "slogan" in str(excinfo.value)


def test_unknown_timezone_is_rejected(tmp_path: Path, config_template: dict) -> None:
    data = copy.deepcopy(config_template)
    data["schedule"]["timezone"] = "Mars/Olympus"

    with pytest.raises(SystemExit) as excinfo:
        load_config(write_config(tmp_path, data))

    assert "unknown timezone" in str(excinfo.value)


def test_unknown_weekday_is_rejected(tmp_path: Path, config_template: dict) -> None:
    data = copy.deepcopy(config_template)
    data["schedule"]["week"]["holiday"] = {"open": "10:00", "close": "18:00"}

    with pytest.raises(SystemExit) as excinfo:
        load_config(write_config(tmp_path, data))

    assert "unknown weekdays" in str(excinfo.value)


@pytest.mark.parametrize("open_at,close_at", [("18:00", "09:00"), ("10:00", "10:00")])
def test_close_must_be_later_than_open(
    tmp_path: Path,
    config_template: dict,
    open_at: str,
    close_at: str,
) -> None:
    data = copy.deepcopy(config_template)
    data["schedule"]["week"]["mon"] = {"open": open_at, "close": close_at}

    with pytest.raises(SystemExit) as excinfo:
        load_config(write_config(tmp_path, data))

    assert "close time must be later" in str(excinfo.value)


def test_duplicate_service_ids_are_rejected(
    tmp_path: Path,
    config_template: dict,
) -> None:
    data = copy.deepcopy(config_template)
    data["services"].append(copy.deepcopy(data["services"][0]))

    with pytest.raises(SystemExit) as excinfo:
        load_config(write_config(tmp_path, data))

    assert "service ids must be unique" in str(excinfo.value)


def test_duplicate_menu_actions_are_rejected(
    tmp_path: Path,
    config_template: dict,
) -> None:
    data = copy.deepcopy(config_template)
    data["menu"].append(copy.deepcopy(data["menu"][0]))

    with pytest.raises(SystemExit) as excinfo:
        load_config(write_config(tmp_path, data))

    assert "menu actions must be unique" in str(excinfo.value)


def test_unknown_menu_action_is_rejected(
    tmp_path: Path,
    config_template: dict,
) -> None:
    data = copy.deepcopy(config_template)
    data["menu"][0]["action"] = "catalog"

    with pytest.raises(SystemExit) as excinfo:
        load_config(write_config(tmp_path, data))

    assert "action" in str(excinfo.value)


def test_service_duration_must_be_positive(
    tmp_path: Path,
    config_template: dict,
) -> None:
    data = copy.deepcopy(config_template)
    data["services"][0]["duration_minutes"] = 0

    with pytest.raises(SystemExit):
        load_config(write_config(tmp_path, data))


def test_service_id_pattern_is_enforced(
    tmp_path: Path,
    config_template: dict,
) -> None:
    data = copy.deepcopy(config_template)
    data["services"][0]["id"] = "Hair Cut!"

    with pytest.raises(SystemExit):
        load_config(write_config(tmp_path, data))


def test_texts_require_seven_weekdays(
    tmp_path: Path,
    config_template: dict,
) -> None:
    data = copy.deepcopy(config_template)
    data["texts"]["weekdays"] = ["Mon", "Tue"]

    with pytest.raises(SystemExit):
        load_config(write_config(tmp_path, data))


@pytest.mark.parametrize("section", ["services", "menu"])
def test_business_lists_cannot_be_empty(
    tmp_path: Path,
    config_template: dict,
    section: str,
) -> None:
    data = copy.deepcopy(config_template)
    data[section] = []

    with pytest.raises(SystemExit):
        load_config(write_config(tmp_path, data))


def test_shop_config_roundtrips_through_pydantic(config_template: dict) -> None:
    config = ShopConfig.model_validate(config_template)

    assert config.model_dump(mode="json")["shop"]["name"] == config.shop.name


class TestSettings:
    def test_admin_ids_accept_commas_and_whitespace(self) -> None:
        settings = Settings(
            _env_file=None,
            bot_token="123:token",
            admin_ids="1, 2  3\n4",
        )

        assert settings.admin_id_set == {1, 2, 3, 4}

    def test_empty_admin_ids_are_allowed(self) -> None:
        settings = Settings(_env_file=None, bot_token="123:token", admin_ids="")

        assert settings.admin_id_set == set()

    def test_non_numeric_admin_ids_are_rejected(self) -> None:
        settings = Settings(_env_file=None, bot_token="123:token", admin_ids="vlad")

        with pytest.raises(ValueError):
            _ = settings.admin_id_set
