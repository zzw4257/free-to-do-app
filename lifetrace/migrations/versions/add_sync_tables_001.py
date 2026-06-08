"""add_sync_tables_001

Revision ID: add_sync_tables_001
Revises: merge_automation_ical_001
Create Date: 2026-06-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "add_sync_tables_001"
down_revision: str | Sequence[str] | None = "merge_automation_ical_001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    existing_tables = set(inspector.get_table_names())
    existing_indexes = {
        table: {index["name"] for index in inspector.get_indexes(table)}
        for table in existing_tables
    }

    def create_index_if_missing(
        name: str,
        table_name: str,
        columns: list[str],
        *,
        unique: bool = False,
    ) -> None:
        if name not in existing_indexes.get(table_name, set()):
            op.create_index(name, table_name, columns, unique=unique)

    if "sync_accounts" not in existing_tables:
        _create_sync_accounts_table()
        existing_indexes["sync_accounts"] = set()
    create_index_if_missing("ix_sync_accounts_provider", "sync_accounts", ["provider"])
    create_index_if_missing(
        "ix_sync_accounts_external_user_id",
        "sync_accounts",
        ["external_user_id"],
    )

    if "sync_entities" not in existing_tables:
        _create_sync_entities_table()
        existing_indexes["sync_entities"] = set()
    create_index_if_missing("ix_sync_entities_provider", "sync_entities", ["provider"])
    create_index_if_missing(
        "ix_sync_entities_resource_type",
        "sync_entities",
        ["resource_type"],
    )
    create_index_if_missing("ix_sync_entities_todo_id", "sync_entities", ["todo_id"])
    create_index_if_missing("ix_sync_entities_external_id", "sync_entities", ["external_id"])
    create_index_if_missing(
        "idx_sync_entities_provider_resource_todo",
        "sync_entities",
        ["provider", "resource_type", "todo_id"],
    )
    create_index_if_missing(
        "idx_sync_entities_provider_resource_external",
        "sync_entities",
        ["provider", "resource_type", "external_id"],
    )

    if "sync_runs" not in existing_tables:
        _create_sync_runs_table()
        existing_indexes["sync_runs"] = set()
    create_index_if_missing("ix_sync_runs_provider", "sync_runs", ["provider"])
    create_index_if_missing("ix_sync_runs_status", "sync_runs", ["status"])

    if "sync_conflicts" not in existing_tables:
        _create_sync_conflicts_table()
        existing_indexes["sync_conflicts"] = set()
    create_index_if_missing("ix_sync_conflicts_provider", "sync_conflicts", ["provider"])
    create_index_if_missing(
        "ix_sync_conflicts_resource_type",
        "sync_conflicts",
        ["resource_type"],
    )
    create_index_if_missing("ix_sync_conflicts_todo_id", "sync_conflicts", ["todo_id"])
    create_index_if_missing(
        "ix_sync_conflicts_external_id",
        "sync_conflicts",
        ["external_id"],
    )
    create_index_if_missing("ix_sync_conflicts_status", "sync_conflicts", ["status"])


def _create_sync_accounts_table() -> None:
    op.create_table(
        "sync_accounts",
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("provider", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("display_name", sqlmodel.sql.sqltypes.AutoString(length=200), nullable=True),
        sa.Column("tenant_id", sqlmodel.sql.sqltypes.AutoString(length=120), nullable=True),
        sa.Column("client_id", sqlmodel.sql.sqltypes.AutoString(length=200), nullable=True),
        sa.Column(
            "external_user_id",
            sqlmodel.sql.sqltypes.AutoString(length=200),
            nullable=True,
        ),
        sa.Column("scopes", sa.Text(), nullable=True),
        sa.Column("access_token", sa.Text(), nullable=True),
        sa.Column("refresh_token", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )


def _create_sync_entities_table() -> None:
    op.create_table(
        "sync_entities",
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("provider", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("resource_type", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("todo_id", sa.Integer(), nullable=True),
        sa.Column("external_id", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
        sa.Column(
            "parent_external_id",
            sqlmodel.sql.sqltypes.AutoString(length=500),
            nullable=True,
        ),
        sa.Column("etag", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
        sa.Column("change_key", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
        sa.Column("delta_token", sa.Text(), nullable=True),
        sa.Column("sync_cursor", sa.Text(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("last_write_origin", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=True),
        sa.Column(
            "last_local_payload_hash",
            sqlmodel.sql.sqltypes.AutoString(length=64),
            nullable=True,
        ),
        sa.Column(
            "last_external_payload_hash",
            sqlmodel.sql.sqltypes.AutoString(length=64),
            nullable=True,
        ),
        sa.PrimaryKeyConstraint("id"),
    )


def _create_sync_runs_table() -> None:
    op.create_table(
        "sync_runs",
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("provider", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("trigger", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("status", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_count", sa.Integer(), nullable=False),
        sa.Column("updated_count", sa.Integer(), nullable=False),
        sa.Column("deleted_count", sa.Integer(), nullable=False),
        sa.Column("conflict_count", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )


def _create_sync_conflicts_table() -> None:
    op.create_table(
        "sync_conflicts",
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("provider", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("resource_type", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("todo_id", sa.Integer(), nullable=True),
        sa.Column("external_id", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
        sa.Column("local_snapshot", sa.Text(), nullable=True),
        sa.Column("remote_snapshot", sa.Text(), nullable=True),
        sa.Column("status", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("resolution", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    existing_tables = set(inspector.get_table_names())

    if "sync_conflicts" in existing_tables:
        op.drop_table("sync_conflicts")

    if "sync_runs" in existing_tables:
        op.drop_table("sync_runs")

    if "sync_entities" in existing_tables:
        op.drop_table("sync_entities")

    if "sync_accounts" in existing_tables:
        op.drop_table("sync_accounts")
