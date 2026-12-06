"""Explicit synthetic demonstration data for the desktop; never contacts Ikariam.

Used ONLY when a backend operator passes --demo. No credentials, login,
network calls, IPC descriptors, real account TOML or game sessions are used.
"""

from __future__ import annotations

from datetime import UTC, datetime

from daedalus.accounts import Account
from daedalus.warehouse import CityWarehouseSnapshot, WarehouseResources


def demo_accounts() -> list[Account]:
    return [
        Account("demo_alpha", "s999-en", "DemoExplorer", "DEMO — Explorer", True),
        Account("demo_beta", "s998-en", "DemoMerchant", "DEMO — Merchant", True),
    ]


def demo_warehouses(account_id: str) -> list[CityWarehouseSnapshot]:
    """Deterministic resource values, current capture time explicitly synthetic."""
    if account_id not in {account.id for account in demo_accounts()}:
        raise KeyError("Unknown demo account")
    captured = datetime.now(UTC).isoformat()

    def snapshot(
        city_id: int, city: str, island: str, values: dict[str, int | None], capacity: int,
    ) -> CityWarehouseSnapshot:
        return CityWarehouseSnapshot(
            account_id=account_id,
            city_id=city_id,
            city_name="DEMO " + city,
            captured_at=captured,
            island=island,
            resources=WarehouseResources(unsecured=values, capacity=capacity),
        )

    if account_id == "demo_alpha":
        return [
            snapshot(101, "Athens", "1:2", {
                "wood": 225_000, "wine": 75_000, "marble": 15_000,
                "glass": None, "sulfur": 0,
            }, 500_000),
            snapshot(102, "Sparta", "1:2", {
                "wood": 60_000, "wine": 25_000, "marble": None,
                "glass": 500, "sulfur": 0,
            }, 200_000),
        ]
    return [
        snapshot(201, "Miletus", "3:4", {
            "wood": 44_000, "wine": 36_000, "marble": 12_000,
            "glass": 0, "sulfur": None,
        }, 220_000),
    ]


def demo_cities(account_id: str) -> list[dict[str, object]]:
    return [
        {"id": warehouse.city_id, "name": warehouse.city_name,
         "coords": warehouse.island, "tradegood": "demo"}
        for warehouse in demo_warehouses(account_id)
    ]


def demo_engine_inventory() -> list[dict[str, object]]:
    """Source-derived inventory, even inside a frozen desktop-only bundle.

    This snapshot is used exclusively for synthetic read-only capabilities.
    It cannot establish a real engine installation or enable task dispatch.
    """
    import json
    import sys
    from pathlib import Path

    from daedalus.engine_registry import inspect_engine

    if not getattr(sys, "frozen", False):
        return [item.to_dict() for item in inspect_engine()]
    root = getattr(sys, "_MEIPASS", None)
    if not isinstance(root, str):
        raise TypeError("Synthetic capability snapshot unavailable")
    path = Path(root) / "daedalus" / "demo_engine_inventory.json"
    try:
        with path.open("rb") as stream:
            raw = stream.read(512 * 1024 + 1)
        if len(raw) > 512 * 1024:
            raise ValueError("Snapshot exceeds limit")
        rows = json.loads(raw)
        if (not isinstance(rows, list) or not 1 <= len(rows) <= 200
                or any(not isinstance(row, dict)
                       or set(row) != {"name", "kind", "module", "menu_codes", "parameters", "config_fields", "structured_cli"}
                       or not isinstance(row["name"], str)
                       or row["kind"] not in ("background_task", "interactive_menu")
                       or row["structured_cli"] is not False
                       or not isinstance(row["config_fields"], list)
                       or not isinstance(row["parameters"], list)
                       or not isinstance(row["menu_codes"], list) for row in rows)
                or len({row["name"] for row in rows}) != len(rows)):
            raise ValueError("Invalid synthetic capability snapshot")
    except (OSError, ValueError, TypeError) as exc:
        raise RuntimeError("Synthetic capability snapshot unavailable") from exc
    return rows
