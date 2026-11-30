"""Read-only access to the legacy MySQL database.

A synchronous SQLAlchemy engine over PyMySQL. The migration never writes to MySQL; run it
with a read-only account. Large tables are read with keyset pagination on ``id`` so memory
stays bounded by ``--batch-size``.

Only whitelisted table names (the constants in the step modules) are interpolated into SQL;
values are always bound parameters.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from typing import Any

from sqlalchemy import TextClause, bindparam, create_engine, text
from sqlalchemy.engine import Engine

Row = dict[str, Any]
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _ident(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"Invalid identifier: {name!r}")
    return f"`{name}`"


class LegacyDB:
    def __init__(self, url: str) -> None:
        self.engine: Engine = create_engine(
            url,
            pool_pre_ping=True,
            connect_args={"charset": "utf8mb4"},
        )
        self._tables: set[str] | None = None
        self._columns: dict[str, set[str]] = {}

    def close(self) -> None:
        self.engine.dispose()

    # --- introspection -----------------------------------------------------------------

    def tables(self) -> set[str]:
        if self._tables is None:
            with self.engine.connect() as conn:
                rows = conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables"
                        " WHERE table_schema = DATABASE()"
                    )
                )
                self._tables = {str(r[0]) for r in rows}
        return self._tables

    def has_table(self, table: str) -> bool:
        return table in self.tables()

    def columns(self, table: str) -> set[str]:
        if table not in self._columns:
            with self.engine.connect() as conn:
                rows = conn.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns"
                        " WHERE table_schema = DATABASE() AND table_name = :t"
                    ),
                    {"t": table},
                )
                self._columns[table] = {str(r[0]) for r in rows}
        return self._columns[table]

    def count(self, table: str, where: str = "", params: dict[str, Any] | None = None) -> int:
        if not self.has_table(table):
            return 0
        sql = f"SELECT COUNT(*) FROM {_ident(table)}" + (f" WHERE {where}" if where else "")
        with self.engine.connect() as conn:
            return int(conn.execute(text(sql), params or {}).scalar_one())

    # --- reading ------------------------------------------------------------------------

    @staticmethod
    def _stmt(sql: str, params: dict[str, Any]) -> TextClause:
        stmt = text(sql)
        expanding = [k for k, v in params.items() if isinstance(v, list | tuple | set)]
        if expanding:
            stmt = stmt.bindparams(*(bindparam(k, expanding=True) for k in expanding))
        return stmt

    def query(self, sql: str, params: dict[str, Any] | None = None) -> list[Row]:
        """Rows as dicts. List/tuple parameters expand (``WHERE id IN :ids``)."""
        params = {k: list(v) if isinstance(v, set) else v for k, v in (params or {}).items()}
        with self.engine.connect() as conn:
            result = conn.execute(self._stmt(sql, params), params)
            return [dict(r._mapping) for r in result]

    def scalar(self, sql: str, params: dict[str, Any] | None = None) -> Any:
        params = params or {}
        with self.engine.connect() as conn:
            return conn.execute(self._stmt(sql, params), params).scalar()

    def all(self, table: str, columns: Sequence[str] | None = None, where: str = "") -> list[Row]:
        """Whole (small) table ordered by id. Missing table -> []."""
        if not self.has_table(table):
            return []
        cols = self._select_list(table, columns)
        sql = f"SELECT {cols} FROM {_ident(table)}"
        if where:
            sql += f" WHERE {where}"
        if "id" in self.columns(table):
            sql += " ORDER BY id"
        return self.query(sql)

    def batches(
        self,
        table: str,
        batch_size: int,
        columns: Sequence[str] | None = None,
        where: str = "",
        params: dict[str, Any] | None = None,
    ) -> Iterator[list[Row]]:
        """Keyset-paginated read (``id > :last ORDER BY id LIMIT n``)."""
        if not self.has_table(table):
            return
        cols = self._select_list(table, columns)
        last = -1
        cond = f" AND ({where})" if where else ""
        while True:
            rows = self.query(
                f"SELECT {cols} FROM {_ident(table)} WHERE id > :_last{cond}"
                f" ORDER BY id LIMIT {int(batch_size)}",
                {**(params or {}), "_last": last},
            )
            if not rows:
                return
            yield rows
            last = int(rows[-1]["id"])
            if len(rows) < batch_size:
                return

    def _select_list(self, table: str, columns: Sequence[str] | None) -> str:
        if not columns:
            return "*"
        available = self.columns(table)
        # Legacy installs differ by version: select what exists, missing columns become NULL.
        parts = [
            _ident(c) if c in available else f"NULL AS {_ident(c)}" for c in dict.fromkeys(columns)
        ]
        return ", ".join(parts)
