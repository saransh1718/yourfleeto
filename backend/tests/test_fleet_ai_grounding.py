import sys
import pytest

from fleet_ai import deterministic_fleet_answer, build_fleet_context


class FakeDB:
    def __init__(self):
        self.trucks = [
            {"id": "t1", "company_id": "c1", "reg_number": "MH12AB1234", "status": "active", "make": "Tata", "model": "Signa"},
            {"id": "t2", "company_id": "c1", "reg_number": "MH14CD5678", "status": "active", "make": "Ashok", "model": "Dost"},
            {"id": "t3", "company_id": "c1", "reg_number": "WB11F3962", "status": "active", "make": "Eicher", "model": "Pro"},
            {"id": "t4", "company_id": "c1", "reg_number": "WB12A6262", "status": "active", "make": "Tata", "model": "Ultra"},
            {"id": "t5", "company_id": "c1", "reg_number": "GJ01EF9999", "status": "idle", "make": "BharatBenz", "model": "3123"},
        ]
        self.drivers = [
            {"id": "d1", "company_id": "c1", "assigned_truck_id": "t1", "status": "active", "name": "Driver 1"},
            {"id": "d2", "company_id": "c1", "assigned_truck_id": "t2", "status": "active", "name": "Driver 2"},
        ]

    async def count(self, table, where):
        rows = self.trucks if table == "trucks" else self.drivers if table == "drivers" else []
        return sum(all(row.get(k) == v for k, v in where.items()) for row in rows)

    async def find_all(self, table, where, order_by="created_at DESC", limit=1000):
        rows = self.trucks if table == "trucks" else self.drivers if table == "drivers" else []
        rows = [r for r in rows if all(r.get(k) == v for k, v in where.items())]
        return rows[:limit]

    async def raw_fetch(self, *args, **kwargs):
        return []

    async def raw_fetchval(self, *args, **kwargs):
        return 0


@pytest.fixture
def fake_db(monkeypatch):
    fake = FakeDB()
    monkeypatch.setitem(sys.modules, "db", fake)
    return fake


@pytest.mark.asyncio
async def test_total_truck_count_is_exact(fake_db):
    result = await deterministic_fleet_answer("how many trucks do i have", "c1")
    assert result["answer"].startswith("You currently have 5 truck(s)")
    assert result["deterministic"] is True
    assert result["data_source"] == "postgres"


@pytest.mark.asyncio
async def test_active_truck_count_does_not_return_total(fake_db):
    result = await deterministic_fleet_answer("how many active trucks do i have", "c1")
    assert result["answer"] == "You currently have 4 active truck(s) in your fleet."


@pytest.mark.asyncio
async def test_wrong_company_is_not_counted(fake_db):
    result = await deterministic_fleet_answer("how many trucks do i have", "another-company")
    assert result["answer"].startswith("You currently have 0 truck(s)")


@pytest.mark.asyncio
async def test_context_uses_exact_count_not_context_limit(fake_db):
    context = await build_fleet_context("how many trucks do i have", "c1")
    assert context["fleet"]["truck_count"] == 5
    assert context["fleet"]["active"] == 4
    assert context["fleet"]["context_truck_rows"] == 5
