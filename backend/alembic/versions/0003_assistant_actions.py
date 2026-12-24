"""Changes proposed by the assistant, waiting for approval

Revision ID: 0003_assistant_actions
Revises: 0002_sla_portal
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_assistant_actions"
down_revision: Union[str, Sequence[str], None] = "0002_sla_portal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_actions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("tool", sa.String(length=40), nullable=False),
        sa.Column("arguments", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], name=op.f("fk_assistant_actions_org_id_organizations"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_assistant_actions_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistant_actions")),
    )
    op.create_index(op.f("ix_assistant_actions_org_id"), "assistant_actions", ["org_id"])
    op.create_index(op.f("ix_assistant_actions_user_id"), "assistant_actions", ["user_id"])


def downgrade() -> None:
    op.drop_table("assistant_actions")
