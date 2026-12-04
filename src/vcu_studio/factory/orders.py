"""Orders: which episodes to produce first (a button, a CLI call or an AI says "make these now").

data/factory_orders.json is a list of orders; the factory works on ordered episodes before the rest, in order, and an order
may pin its episodes to one device. Committed episodes drop out by themselves."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.factory.episodes import season_of

ORDERS_FILE = "factory_orders.json"
MAX_PER_ORDER = 12
DEVICES = ("auto", "gpu", "colab")


class OrderError(Exception):
    code = "BAD_ORDER"


def load(root: Path) -> list[dict[str, Any]]:
    file = root / "data" / ORDERS_FILE
    return list(json.loads(file.read_text(encoding="utf-8"))) if file.exists() else []


def _save(root: Path, orders: list[dict[str, Any]]) -> None:
    atomic_write_text(root / "data" / ORDERS_FILE, json.dumps(orders, ensure_ascii=False, indent=1))


def add(root: Path, episodes: list[int], by: str, device: str = "auto", now: float | None = None) -> dict[str, Any]:
    if device not in DEVICES:
        raise OrderError(f"device must be one of {', '.join(DEVICES)}")
    episodes = list(dict.fromkeys(episodes))
    if not episodes or min(episodes) < 1:
        raise OrderError("give at least one episode number (1 or more)")
    if len(episodes) > MAX_PER_ORDER:
        raise OrderError(f"at most {MAX_PER_ORDER} episodes per order")
    orders = load(root)
    order = {
        "id": max((o["id"] for o in orders), default=0) + 1,
        "episodes": episodes,
        "device": device,
        "by": by,
        "created": now or time.time(),
    }
    _save(root, [*orders, order])
    return order


def season_episodes(season: int, last: int) -> list[int]:
    return [n for n in range(1, last + 1) if season_of(n) == season]


def cancel(root: Path, episode: int) -> bool:
    """Take an episode out of every order (work already started is not stopped). False if it was in none."""
    orders, found = [], False
    for order in load(root):
        kept = [n for n in order["episodes"] if n != episode]
        found = found or len(kept) != len(order["episodes"])
        if kept:
            orders.append({**order, "episodes": kept})
    _save(root, orders)
    return found


def forget_committed(root: Path, committed: int) -> None:
    """Drop finished episodes from the orders (called by the factory every tick)."""
    orders = load(root)
    kept = [{**o, "episodes": [n for n in o["episodes"] if n > committed]} for o in orders]
    kept = [o for o in kept if o["episodes"]]
    if kept != orders:
        _save(root, kept)


def priority(root: Path) -> tuple[list[int], dict[int, str]]:
    """Episodes in the order they were asked for, and the device an order pinned them to."""
    order_list: list[int] = []
    pins: dict[int, str] = {}
    for order in load(root):
        for n in order["episodes"]:
            if n not in order_list:
                order_list.append(n)
                if order["device"] != "auto":
                    pins[n] = order["device"]
    return order_list, pins
