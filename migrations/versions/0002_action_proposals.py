"""Persist agent action proposals and one-use confirmation references."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "action_proposal",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("contact_id", sa.Uuid(), sa.ForeignKey("autocare.contact_link.id"), nullable=False),
        sa.Column("token_digest", sa.String(64), nullable=False, unique=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("arguments", postgresql.JSONB(), nullable=False),
        sa.Column("expected_version", sa.BigInteger()),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_receipt_id", sa.Uuid(), sa.ForeignKey("autocare.command_receipt.id"), unique=True),
        sa.Column("confirmation_ref", sa.Text()),
        sa.UniqueConstraint("contact_id", "confirmation_ref", name="proposal_confirmation_once"),
        schema="autocare",
    )
    op.create_index("proposal_contact_expiry", "action_proposal", ["contact_id", "expires_at"], schema="autocare")


def downgrade():
    op.drop_table("action_proposal", schema="autocare")
