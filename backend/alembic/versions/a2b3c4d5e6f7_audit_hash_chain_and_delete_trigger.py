"""add audit log hash chain, user_role snapshot, and no-delete DB triggers

Revision ID: a2b3c4d5e6f7
Revises: f1b2c3d4e506
Create Date: 2026-12-07 18:10:00.000000
"""
from datetime import datetime, timezone
import hashlib
import json
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "f1b2c3d4e506"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _hash_row(
    seq_no: int,
    prev_hash: str,
    user_id,
    username,
    user_role,
    action,
    entity_type,
    entity_id,
    application_id,
    model_version,
    previous_values,
    updated_values,
    details,
    ts_val,
) -> str:
    if isinstance(ts_val, str):
        norm = ts_val.strip().replace(" ", "T")
        if norm.endswith("+00:00"):
            norm = norm[:-6]
        if "." not in norm:
            norm = f"{norm}.000000"
        ts_str = f"{norm.rstrip('Z')}Z"
    else:
        utc_ts = ts_val.replace(tzinfo=timezone.utc) if ts_val.tzinfo is None else ts_val.astimezone(timezone.utc)
        ts_str = utc_ts.strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    payload = {
        "sequence_no": int(seq_no),
        "previous_hash": prev_hash,
        "user_id": user_id,
        "username": username,
        "user_role": user_role,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "application_id": application_id,
        "model_version": model_version,
        "previous_values": previous_values,
        "updated_values": updated_values,
        "details": details,
        "timestamp": ts_str,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_write_once")
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_write_once ON audit_logs")

    with op.batch_alter_table("audit_logs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("sequence_no", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("previous_hash", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("entry_hash", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("user_role", sa.String(length=32), nullable=True))

    # Detach cascading ON DELETE SET NULL FK on audit_logs.application_id in SQLite so DELETE loan_applications never mutates audit_logs
    if bind.dialect.name == "sqlite":
        rows = bind.execute(
            sa.text(
                "SELECT al.id, al.user_id, al.username, u.role, al.action, al.entity_type, al.entity_id, "
                "al.application_id, al.model_version, al.previous_values, al.updated_values, al.details, al.timestamp "
                "FROM audit_logs al LEFT JOIN users u ON al.user_id = u.id ORDER BY al.id ASC"
            )
        ).fetchall()
    else:
        rows = bind.execute(
            sa.text(
                "SELECT al.id, al.user_id, al.username, u.role, al.action, al.entity_type, al.entity_id, "
                "al.application_id, al.model_version, al.previous_values, al.updated_values, al.details, al.timestamp "
                "FROM audit_logs al LEFT JOIN users u ON al.user_id = u.id ORDER BY al.id ASC"
            )
        ).fetchall()

    prev_hash = "0" * 64
    for seq, r in enumerate(rows, start=1):
        role_val = r[3] or ("system" if (r[2] == "system" or r[1] is None) else None)
        prev_vals = json.loads(r[9]) if isinstance(r[9], str) else r[9]
        upd_vals = json.loads(r[10]) if isinstance(r[10], str) else r[10]
        digest = _hash_row(
            seq,
            prev_hash,
            r[1],
            r[2],
            role_val,
            r[4],
            r[5],
            r[6],
            r[7],
            r[8],
            prev_vals,
            upd_vals,
            r[11],
            r[12],
        )
        bind.execute(
            sa.text(
                "UPDATE audit_logs SET sequence_no = :seq, previous_hash = :ph, entry_hash = :eh, user_role = :ur WHERE id = :id"
            ),
            {"seq": seq, "ph": prev_hash, "eh": digest, "ur": role_val, "id": r[0]},
        )
        prev_hash = digest

    if bind.dialect.name == "sqlite":
        clean_audit_table = sa.Table(
            "audit_logs",
            sa.MetaData(),
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("sequence_no", sa.Integer(), nullable=False),
            sa.Column("previous_hash", sa.String(length=64), nullable=False),
            sa.Column("entry_hash", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("username", sa.String(length=64), nullable=True),
            sa.Column("user_role", sa.String(length=32), nullable=True),
            sa.Column("action", sa.String(length=80), nullable=False),
            sa.Column("entity_type", sa.String(length=64), nullable=False),
            sa.Column("entity_id", sa.String(length=64), nullable=True),
            sa.Column("application_id", sa.Integer(), nullable=True),
            sa.Column("model_version", sa.String(length=40), nullable=True),
            sa.Column("previous_values", sa.JSON(), nullable=True),
            sa.Column("updated_values", sa.JSON(), nullable=True),
            sa.Column("ip_address", sa.String(length=64), nullable=True),
            sa.Column("details", sa.Text(), nullable=True),
            sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        with op.batch_alter_table("audit_logs", copy_from=clean_audit_table, recreate="always") as batch_op:
            batch_op.create_index("ix_audit_logs_id", ["id"], unique=False)
            batch_op.create_index("ix_audit_logs_sequence_no", ["sequence_no"], unique=True)
            batch_op.create_index("ix_audit_logs_entry_hash", ["entry_hash"], unique=False)
            batch_op.create_index("ix_audit_logs_user_id", ["user_id"], unique=False)
            batch_op.create_index("ix_audit_logs_user_role", ["user_role"], unique=False)
            batch_op.create_index("ix_audit_logs_action", ["action"], unique=False)
            batch_op.create_index("ix_audit_logs_entity_type", ["entity_type"], unique=False)
            batch_op.create_index("ix_audit_logs_entity_id", ["entity_id"], unique=False)
            batch_op.create_index("ix_audit_logs_application_id", ["application_id"], unique=False)
            batch_op.create_index("ix_audit_logs_timestamp", ["timestamp"], unique=False)
            batch_op.create_index("ix_audit_logs_created_at", ["created_at"], unique=False)
            batch_op.create_index("ix_audit_action_ts", ["action", "timestamp"], unique=False)
    else:
        for fk in sa.inspect(bind).get_foreign_keys("audit_logs"):
            if fk.get("referred_table") == "loan_applications" and fk.get("name"):
                op.drop_constraint(fk["name"], "audit_logs", type_="foreignkey")
        with op.batch_alter_table("audit_logs", schema=None) as batch_op:
            batch_op.alter_column("sequence_no", existing_type=sa.Integer(), nullable=False)
            batch_op.alter_column("previous_hash", existing_type=sa.String(length=64), nullable=False)
            batch_op.alter_column("entry_hash", existing_type=sa.String(length=64), nullable=False)
            batch_op.create_index("ix_audit_logs_sequence_no", ["sequence_no"], unique=True)
            batch_op.create_index("ix_audit_logs_entry_hash", ["entry_hash"], unique=False)
            batch_op.create_index("ix_audit_logs_user_role", ["user_role"], unique=False)

    if bind.dialect.name == "sqlite":
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_audit_logs_write_once
            BEFORE UPDATE ON audit_logs
            FOR EACH ROW
            BEGIN
                SELECT RAISE(ABORT, 'audit_logs is strictly append-only; created_at is write-once and UPDATE is prohibited');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
            BEFORE DELETE ON audit_logs
            FOR EACH ROW
            BEGIN
                SELECT RAISE(ABORT, 'audit_logs is strictly append-only; DELETE is prohibited');
            END;
            """
        )
    elif bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION fn_audit_logs_write_once() RETURNS TRIGGER AS $$
            BEGIN
                RAISE EXCEPTION 'audit_logs is strictly append-only; UPDATE and DELETE are prohibited';
            END;
            $$ LANGUAGE plpgsql;
            DROP TRIGGER IF EXISTS trg_audit_logs_write_once ON audit_logs;
            CREATE TRIGGER trg_audit_logs_write_once
            BEFORE UPDATE OR DELETE ON audit_logs
            FOR EACH ROW EXECUTE FUNCTION fn_audit_logs_write_once();
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_delete")
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_write_once")
    elif bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_write_once ON audit_logs")
        op.execute("DROP FUNCTION IF EXISTS fn_audit_logs_write_once()")

    with op.batch_alter_table("audit_logs", schema=None) as batch_op:
        batch_op.drop_index("ix_audit_logs_user_role")
        batch_op.drop_index("ix_audit_logs_entry_hash")
        batch_op.drop_index("ix_audit_logs_sequence_no")
        batch_op.drop_column("user_role")
        batch_op.drop_column("entry_hash")
        batch_op.drop_column("previous_hash")
        batch_op.drop_column("sequence_no")
