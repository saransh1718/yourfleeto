"""Postgres (Supabase-compatible) database layer for YourFleetAI v2.
Provides an asyncpg pool + generic CRUD helpers with the same shape as the
prior Motor-based code, so endpoint logic barely changes.
"""
import os
import json
import asyncio
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
import asyncpg

log = logging.getLogger("yourfleetai.db")

_pool: Optional[asyncpg.Pool] = None
ROOT = Path(__file__).parent


async def _init_conn(conn: asyncpg.Connection):
    """Register JSON codecs so we can pass/receive dicts/lists directly."""
    await conn.set_type_codec(
        "jsonb",
        encoder=json.dumps,
        decoder=json.loads,
        schema="pg_catalog",
    )
    await conn.set_type_codec(
        "json",
        encoder=json.dumps,
        decoder=json.loads,
        schema="pg_catalog",
    )


async def init_db() -> asyncpg.Pool:
    """Create pool + run schema.sql (idempotent). Retries with short timeouts
    so paused/unreachable databases fail fast with clear logs instead of hanging.
    Auto-enables SSL for remote hosts (required by Supabase, Neon, etc)."""
    global _pool
    if _pool:
        return _pool
    dsn = os.environ.get("DATABASE_URL", "").strip()
    if not dsn:
        raise RuntimeError("DATABASE_URL environment variable is not configured")
    # Force SSL for remote hosts (Supabase, Neon, Railway etc require it)
    is_local = "localhost" in dsn or "127.0.0.1" in dsn
    ssl_mode = None if is_local else "require"
    last_err = None
    for i in range(3):
        try:
            _pool = await asyncpg.create_pool(
                dsn=dsn,
                min_size=1,
                max_size=10,
                init=_init_conn,
                statement_cache_size=0,  # Supabase pooler compatibility
                ssl=ssl_mode,
                timeout=10,
                command_timeout=30,
            )
            break
        except Exception as e:
            last_err = e
            log.warning(f"DB connect attempt {i+1}/3 failed: {e}")
            if i < 2:
                await asyncio.sleep(i + 1)
    if not _pool:
        raise RuntimeError(
            "Could not connect to Postgres (check if Supabase is paused and that "
            f"DATABASE_URL uses the Transaction Pooler port 6543): {last_err}"
        )

    schema = (ROOT / "schema.sql").read_text()
    async with _pool.acquire() as conn:
        await conn.execute(schema)
    log.info(f"Postgres pool ready · schema applied · ssl={'yes' if ssl_mode else 'no (localhost)'}")
    return _pool


async def ping() -> bool:
    """Return True if the Postgres pool responds to SELECT 1."""
    if _pool is None:
        return False
    try:
        val = await _pool.fetchval("SELECT 1", timeout=5)
        return val == 1
    except Exception:
        return False


async def close_db():
    global _pool
    if _pool:
        await _pool.close()
        _pool = None


def pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("DB pool not initialised")
    return _pool


def _rec_to_dict(rec: Optional[asyncpg.Record]) -> Optional[dict]:
    return dict(rec) if rec is not None else None


# ------------------------------------------------------------------
# Generic CRUD helpers — same-shape API as before
# ------------------------------------------------------------------
async def insert(table: str, data: Dict[str, Any]) -> dict:
    """INSERT ... RETURNING *"""
    cols = list(data.keys())
    placeholders = ", ".join(f"${i+1}" for i in range(len(cols)))
    quoted = ", ".join(f'"{c}"' for c in cols)
    sql = f'INSERT INTO {table} ({quoted}) VALUES ({placeholders}) RETURNING *'
    row = await pool().fetchrow(sql, *data.values())
    return _rec_to_dict(row)


async def find_one(table: str, where: Dict[str, Any]) -> Optional[dict]:
    if not where:
        return None
    conds = " AND ".join(f'"{k}" = ${i+1}' for i, k in enumerate(where.keys()))
    sql = f"SELECT * FROM {table} WHERE {conds} LIMIT 1"
    row = await pool().fetchrow(sql, *where.values())
    return _rec_to_dict(row)


async def find_all(
    table: str,
    where: Dict[str, Any],
    order_by: str = "created_at DESC",
    limit: int = 1000,
) -> List[dict]:
    conds = " AND ".join(f'"{k}" = ${i+1}' for i, k in enumerate(where.keys()))
    where_clause = f"WHERE {conds}" if conds else ""
    sql = f"SELECT * FROM {table} {where_clause} ORDER BY {order_by} LIMIT {int(limit)}"
    rows = await pool().fetch(sql, *where.values())
    return [dict(r) for r in rows]


async def update(table: str, where: Dict[str, Any], data: Dict[str, Any]) -> Optional[dict]:
    if not data:
        return await find_one(table, where)
    set_parts = ", ".join(f'"{k}" = ${i+1}' for i, k in enumerate(data.keys()))
    n = len(data)
    where_parts = " AND ".join(f'"{k}" = ${n+i+1}' for i, k in enumerate(where.keys()))
    sql = f"UPDATE {table} SET {set_parts} WHERE {where_parts} RETURNING *"
    row = await pool().fetchrow(sql, *data.values(), *where.values())
    return _rec_to_dict(row)


async def delete(table: str, where: Dict[str, Any]) -> int:
    conds = " AND ".join(f'"{k}" = ${i+1}' for i, k in enumerate(where.keys()))
    sql = f"DELETE FROM {table} WHERE {conds}"
    res = await pool().execute(sql, *where.values())
    # asyncpg returns "DELETE N" — parse count
    try:
        return int(res.split()[-1])
    except Exception:
        return 0


async def count(table: str, where: Dict[str, Any]) -> int:
    conds = " AND ".join(f'"{k}" = ${i+1}' for i, k in enumerate(where.keys()))
    where_clause = f"WHERE {conds}" if conds else ""
    sql = f"SELECT COUNT(*) FROM {table} {where_clause}"
    return await pool().fetchval(sql, *where.values())


async def raw_fetch(sql: str, *args) -> List[dict]:
    rows = await pool().fetch(sql, *args)
    return [dict(r) for r in rows]


async def raw_fetchval(sql: str, *args):
    return await pool().fetchval(sql, *args)


def filter_model_fields(Model, data: Dict[str, Any]) -> Dict[str, Any]:
    """Keep only keys that exist on the Pydantic model."""
    allowed = set(Model.model_fields.keys())
    return {k: v for k, v in data.items() if k in allowed}
