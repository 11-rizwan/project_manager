import argparse
import os
import sqlite3
from datetime import datetime
from pathlib import Path

import sqlalchemy as sa

from project_management.models import Base, Project, Task, User


TABLES = (User.__table__, Project.__table__, Task.__table__)
DATETIME_COLUMNS = {
    "users": ("created_at",),
    "projects": ("created_at",),
    "tasks": ("due_date", "created_at"),
}


def parse_datetime(value):
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def read_sqlite_rows(sqlite_file):
    if not sqlite_file.is_file():
        raise FileNotFoundError(f"SQLite database not found: {sqlite_file}")

    with sqlite3.connect(sqlite_file) as source:
        source.row_factory = sqlite3.Row
        existing_tables = {
            row["name"]
            for row in source.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

        missing_tables = {table.name for table in TABLES} - existing_tables
        if missing_tables:
            raise RuntimeError(
                "SQLite database is missing tables: "
                + ", ".join(sorted(missing_tables))
            )

        rows_by_table = {}
        for table in TABLES:
            rows = [
                dict(row)
                for row in source.execute(f'SELECT * FROM "{table.name}"')
            ]
            expected_columns = {column.name for column in table.columns}
            for row in rows:
                missing_columns = expected_columns - row.keys()
                if missing_columns:
                    raise RuntimeError(
                        f"SQLite table {table.name} is missing columns: "
                        + ", ".join(sorted(missing_columns))
                    )

                for column in DATETIME_COLUMNS.get(table.name, ()):
                    row[column] = parse_datetime(row[column])
                if table.name == "projects":
                    row["owner_id"] = int(row["owner_id"])

            rows_by_table[table.name] = [
                {key: value for key, value in row.items() if key in expected_columns}
                for row in rows
            ]

    return rows_by_table


def migrate(sqlite_file, database_url):
    if not database_url or not database_url.startswith("postgresql"):
        raise RuntimeError("DATABASE_URL must be set to a PostgreSQL connection URL")

    rows_by_table = read_sqlite_rows(sqlite_file)
    engine = sa.create_engine(database_url, pool_pre_ping=True)

    try:
        Base.metadata.create_all(bind=engine)

        with engine.begin() as target:
            existing_counts = {
                table.name: target.execute(
                    sa.select(sa.func.count()).select_from(table)
                ).scalar_one()
                for table in TABLES
            }
            populated_tables = [
                name for name, count in existing_counts.items() if count
            ]
            if populated_tables:
                raise RuntimeError(
                    "Refusing to migrate into non-empty PostgreSQL tables: "
                    + ", ".join(populated_tables)
                )

            for table in TABLES:
                rows = rows_by_table[table.name]
                if not rows:
                    continue

                target.execute(table.insert(), rows)
                max_id = max(row["id"] for row in rows)
                target.execute(
                    sa.text(
                        "SELECT setval(pg_get_serial_sequence(:table_name, 'id'), "
                        ":max_id, true)"
                    ),
                    {"table_name": table.name, "max_id": max_id},
                )

        return {name: len(rows) for name, rows in rows_by_table.items()}
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(
        description="Copy users, projects, and tasks from SQLite into PostgreSQL."
    )
    parser.add_argument(
        "--sqlite-file",
        type=Path,
        default=Path("app.db"),
        help="Path to the SQLite database (default: app.db)",
    )
    args = parser.parse_args()

    counts = migrate(args.sqlite_file, os.getenv("DATABASE_URL"))
    print("SQLite data copied to PostgreSQL:")
    for table, count in counts.items():
        print(f"  {table}: {count}")
    print("The source SQLite database was not modified.")


if __name__ == "__main__":
    main()
