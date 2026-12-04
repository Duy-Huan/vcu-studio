import json
from pathlib import Path

import pytest

from vcu_studio.factory import orders, settings
from vcu_studio.factory.config import FactoryConfig


def test_orders_keep_the_asked_order_and_pins(root: Path) -> None:
    assert orders.load(root) == [] and orders.priority(root) == ([], {})
    first = orders.add(root, [14, 13, 14], "web", now=5.0)
    second = orders.add(root, [20, 13], "ai", "colab", now=6.0)
    assert (first["id"], first["episodes"], second["id"]) == (1, [14, 13], 2)
    assert orders.priority(root) == ([14, 13, 20], {20: "colab"})


def test_bad_orders_are_refused(root: Path) -> None:
    with pytest.raises(orders.OrderError, match="device"):
        orders.add(root, [1], "x", "tpu")
    with pytest.raises(orders.OrderError, match="at least one"):
        orders.add(root, [], "x")
    with pytest.raises(orders.OrderError, match="at least one"):
        orders.add(root, [0], "x")
    with pytest.raises(orders.OrderError, match="at most 12"):
        orders.add(root, list(range(1, 14)), "x")


def test_cancel_and_committed_episodes_leave_the_orders(root: Path) -> None:
    orders.add(root, [13, 14], "x")
    orders.add(root, [15], "x")
    assert orders.cancel(root, 15) is True and orders.cancel(root, 99) is False
    assert [o["episodes"] for o in orders.load(root)] == [[13, 14]]
    orders.forget_committed(root, 13)
    assert [o["episodes"] for o in orders.load(root)] == [[14]]
    orders.forget_committed(root, 14)
    assert orders.load(root) == []
    orders.forget_committed(root, 20)  # nothing to rewrite


def test_season_episodes() -> None:
    assert orders.season_episodes(2, 426) == list(range(11, 21))
    assert orders.season_episodes(4, 426)[0] == 31


def test_settings_are_validated_and_override_the_config(root: Path) -> None:
    base = FactoryConfig()
    assert settings.overrides(root) == {} and settings.effective(root, base) == base
    new = settings.set_value(root, base, "colab_gpu", "l4")
    assert new.colab_gpu == "L4" and settings.effective(root, base).colab_gpu == "L4"
    settings.set_value(root, base, "last_episode", 36)
    assert settings.overrides(root) == {"colab_gpu": "L4", "last_episode": 36}
    for key, value, message in (
        ("drive_dir", "/etc", "cannot be changed"),
        ("colab_gpu", "H200", "must be one of"),
        ("last_episode", 0, "not valid"),
    ):
        with pytest.raises(settings.SettingsError, match=message):
            settings.set_value(root, base, key, value)
    (root / "data" / "factory_settings.json").write_text(json.dumps({"last_episode": -1}))
    assert settings.effective(root, base) == base  # a broken override file never stops the factory
