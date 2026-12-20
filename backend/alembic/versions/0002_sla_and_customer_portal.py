"""SLA policies and timers, customer role, internal notes

Revision ID: 0002_sla_portal
Revises: d14e93d044e9
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_sla_portal"
down_revision: Union[str, Sequence[str], None] = "d14e93d044e9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sla_policies",
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.Column("response_minutes", sa.Integer(), nullable=False),
        sa.Column("resolution_minutes", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "response_minutes > 0 AND resolution_minutes >= response_minutes",
            name=op.f("ck_sla_policies_targets_valid"),
        ),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], name=op.f("fk_sla_policies_org_id_organizations"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("org_id", "priority", name=op.f("pk_sla_policies")),
    )

    # batch mode rebuilds the table on SQLite, which can't alter constraints in place
    with op.batch_alter_table("memberships") as batch:
        batch.add_column(sa.Column("company", sa.String(length=200), nullable=True))
        batch.drop_constraint(op.f("ck_memberships_role_valid"), type_="check")
        batch.create_check_constraint("role_valid", "role in ('admin', 'agent', 'viewer', 'customer')")

    with op.batch_alter_table("work_items") as batch:
        batch.add_column(sa.Column("first_response_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("sla_paused_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("sla_paused_seconds", sa.Integer(), server_default="0", nullable=False))

    with op.batch_alter_table("comments") as batch:
        batch.add_column(sa.Column("internal", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("comments") as batch:
        batch.drop_column("internal")
    with op.batch_alter_table("work_items") as batch:
        batch.drop_column("sla_paused_seconds")
        batch.drop_column("sla_paused_at")
        batch.drop_column("first_response_at")
    op.execute("DELETE FROM memberships WHERE role = 'customer'")
    with op.batch_alter_table("memberships") as batch:
        batch.drop_constraint(op.f("ck_memberships_role_valid"), type_="check")
        batch.create_check_constraint("role_valid", "role in ('admin', 'agent', 'viewer')")
        batch.drop_column("company")
    op.drop_table("sla_policies")
