"""reminders and voice tables

Revision ID: a7c3e9d41b20
Revises: 5f9913f07bfa
Create Date: 2026-11-12 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7c3e9d41b20'
down_revision: Union[str, Sequence[str], None] = '5f9913f07bfa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Reviewed by hand: creates only new tables; existing tables untouched.
    op.create_table('reminder_settings',
    sa.Column('customer_id', sa.String(), nullable=False),
    sa.Column('do_not_remind', sa.Boolean(), nullable=False),
    sa.Column('phone', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("phone IS NULL OR (length(phone) BETWEEN 8 AND 15 AND substr(phone, 1, 1) <> '0')", name='ck_reminder_settings_phone'),
    sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ),
    sa.PrimaryKeyConstraint('customer_id')
    )
    op.create_table('reminders',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('customer_id', sa.String(), nullable=False),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('language', sa.String(), nullable=False),
    sa.Column('shop_name', sa.String(), nullable=True),
    sa.Column('include_proof_note', sa.Boolean(), nullable=False),
    sa.Column('message_text', sa.Text(), nullable=False),
    sa.Column('balance_paisa', sa.BigInteger(), nullable=False),
    sa.Column('oldest_unpaid_date', sa.String(), nullable=False),
    sa.Column('days_overdue', sa.Integer(), nullable=False),
    sa.Column('oldest_unpaid_entry_id', sa.String(), nullable=False),
    sa.Column('proof_source', sa.String(), nullable=False),
    sa.Column('proof_available', sa.Boolean(), nullable=False),
    sa.Column('proof_filename', sa.String(), nullable=True),
    sa.Column('share_link', sa.Text(), nullable=True),
    sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("status IN ('draft','approved','discarded')", name='ck_reminder_status'),
    sa.CheckConstraint("language IN ('urdu','roman_urdu')", name='ck_reminder_language'),
    sa.CheckConstraint('balance_paisa > 0', name='ck_reminder_balance_positive'),
    sa.CheckConstraint('days_overdue >= 0', name='ck_reminder_days_overdue'),
    sa.CheckConstraint('(status = \'approved\') = (share_link IS NOT NULL AND approved_at IS NOT NULL)', name='ck_reminder_share_iff_approved'),
    sa.CheckConstraint('(proof_filename IS NOT NULL) = proof_available', name='ck_reminder_proof_consistent'),
    sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ),
    sa.ForeignKeyConstraint(['oldest_unpaid_entry_id'], ['entries.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_reminders_created_at', 'reminders', ['created_at'], unique=False)
    op.create_index('ix_reminders_customer_status', 'reminders', ['customer_id', 'status'], unique=False)
    op.create_index('uq_reminder_open_draft', 'reminders', ['customer_id'], unique=True,
                    sqlite_where=sa.text("status = 'draft'"),
                    postgresql_where=sa.text("status = 'draft'"))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('uq_reminder_open_draft', table_name='reminders',
                  sqlite_where=sa.text("status = 'draft'"),
                  postgresql_where=sa.text("status = 'draft'"))
    op.drop_index('ix_reminders_customer_status', table_name='reminders')
    op.drop_index('ix_reminders_created_at', table_name='reminders')
    op.drop_table('reminders')
    op.drop_table('reminder_settings')
