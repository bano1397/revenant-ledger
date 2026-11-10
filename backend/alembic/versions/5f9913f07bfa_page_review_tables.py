"""page review tables

Revision ID: 5f9913f07bfa
Revises: d376991b72f7
Create Date: 2026-11-10 18:40:30.800376

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5f9913f07bfa'
down_revision: Union[str, Sequence[str], None] = 'd376991b72f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Reviewed by hand: creates only new tables; existing tables untouched.
    op.create_table('import_batches',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('year', sa.Integer(), nullable=True),
    sa.Column('submitted_count', sa.Integer(), nullable=False),
    sa.Column('rejected_files', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('pages',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('page_number', sa.Integer(), nullable=True),
    sa.Column('year', sa.Integer(), nullable=True),
    sa.Column('import_batch_id', sa.String(), nullable=True),
    sa.Column('image_key', sa.String(), nullable=False),
    sa.Column('image_format', sa.String(), nullable=False),
    sa.Column('image_sha256', sa.String(length=64), nullable=False),
    sa.Column('schema_name', sa.String(), nullable=True),
    sa.Column('model_used', sa.String(), nullable=True),
    sa.Column('fallback_used', sa.Boolean(), nullable=False),
    sa.Column('models_tried', sa.JSON(), nullable=False),
    sa.Column('read_attempts', sa.Integer(), nullable=False),
    sa.Column('last_error_code', sa.String(), nullable=True),
    sa.Column('reading_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('written_total_paisa', sa.BigInteger(), nullable=True),
    sa.Column('computed_total_paisa', sa.BigInteger(), nullable=True),
    sa.Column('difference_paisa', sa.BigInteger(), nullable=True),
    sa.Column('arithmetic_mismatch', sa.Boolean(), nullable=True),
    sa.Column('excluded_row_count', sa.Integer(), nullable=True),
    sa.Column('warnings', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("status IN ('queued','reading','pending_read','ready_for_review','reviewed')", name='ck_page_status'),
    sa.CheckConstraint('page_number IS NULL OR page_number >= 1', name='ck_page_number'),
    sa.CheckConstraint('year IS NULL OR (year >= 1900 AND year <= 2100)', name='ck_page_year'),
    sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('pages', schema=None) as batch_op:
        batch_op.create_index('ix_pages_created_at', ['created_at'], unique=False)
        batch_op.create_index('ix_pages_image_sha256', ['image_sha256'], unique=False)
        batch_op.create_index('ix_pages_import_batch_id', ['import_batch_id'], unique=False)
        batch_op.create_index('ix_pages_status', ['status'], unique=False)

    op.create_table('audit_reports',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('page_id', sa.String(), nullable=False),
    sa.Column('import_batch_id', sa.String(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('generated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('reference_date', sa.String(), nullable=True),
    sa.Column('model_used', sa.String(), nullable=True),
    sa.Column('totals_status', sa.String(), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.CheckConstraint('revision >= 1', name='ck_audit_report_revision'),
    sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], ),
    sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('page_id')
    )
    with op.batch_alter_table('audit_reports', schema=None) as batch_op:
        batch_op.create_index('ix_audit_reports_import', ['import_batch_id'], unique=False)

    op.create_table('page_rows',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('page_id', sa.String(), nullable=False),
    sa.Column('line_number', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('date_ai', sa.String(), nullable=True),
    sa.Column('date_current', sa.String(), nullable=True),
    sa.Column('date_confidence', sa.String(), nullable=False),
    sa.Column('date_unclear', sa.Boolean(), nullable=False),
    sa.Column('date_raw', sa.String(), nullable=True),
    sa.Column('date_edited', sa.Boolean(), nullable=False),
    sa.Column('customer_ai', sa.String(), nullable=True),
    sa.Column('customer_current', sa.String(), nullable=True),
    sa.Column('customer_confidence', sa.String(), nullable=False),
    sa.Column('customer_unclear', sa.Boolean(), nullable=False),
    sa.Column('customer_raw', sa.String(), nullable=True),
    sa.Column('customer_edited', sa.Boolean(), nullable=False),
    sa.Column('item_ai', sa.String(), nullable=True),
    sa.Column('item_current', sa.String(), nullable=True),
    sa.Column('item_confidence', sa.String(), nullable=False),
    sa.Column('item_unclear', sa.Boolean(), nullable=False),
    sa.Column('item_raw', sa.String(), nullable=True),
    sa.Column('item_edited', sa.Boolean(), nullable=False),
    sa.Column('amount_paisa_ai', sa.BigInteger(), nullable=True),
    sa.Column('amount_paisa_current', sa.BigInteger(), nullable=True),
    sa.Column('amount_paisa_confidence', sa.String(), nullable=False),
    sa.Column('amount_paisa_unclear', sa.Boolean(), nullable=False),
    sa.Column('amount_paisa_raw', sa.String(), nullable=True),
    sa.Column('amount_paisa_edited', sa.Boolean(), nullable=False),
    sa.Column('type_ai', sa.String(), nullable=True),
    sa.Column('type_current', sa.String(), nullable=True),
    sa.Column('type_confidence', sa.String(), nullable=False),
    sa.Column('type_unclear', sa.Boolean(), nullable=False),
    sa.Column('type_raw', sa.String(), nullable=True),
    sa.Column('type_edited', sa.Boolean(), nullable=False),
    sa.Column('bbox_x_min', sa.Float(), nullable=False),
    sa.Column('bbox_y_min', sa.Float(), nullable=False),
    sa.Column('bbox_x_max', sa.Float(), nullable=False),
    sa.Column('bbox_y_max', sa.Float(), nullable=False),
    sa.Column('warnings', sa.JSON(), nullable=False),
    sa.Column('customer_id', sa.String(), nullable=True),
    sa.Column('link_status', sa.String(), nullable=False),
    sa.Column('entry_id', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("date_confidence IN ('high','medium','low') AND customer_confidence IN ('high','medium','low') AND item_confidence IN ('high','medium','low') AND amount_paisa_confidence IN ('high','medium','low') AND type_confidence IN ('high','medium','low')", name='ck_page_row_confidence'),
    sa.CheckConstraint("link_status IN ('unresolved','auto_exact','shopkeeper')", name='ck_page_row_link'),
    sa.CheckConstraint("status IN ('proposed','confirmed','rejected')", name='ck_page_row_status'),
    sa.CheckConstraint('amount_paisa_current IS NULL OR amount_paisa_current >= 0', name='ck_page_row_amount'),
    sa.CheckConstraint('line_number >= 1', name='ck_page_row_line'),
    sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ),
    sa.ForeignKeyConstraint(['entry_id'], ['entries.id'], ),
    sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('entry_id', name='uq_page_row_entry'),
    sa.UniqueConstraint('page_id', 'line_number', name='uq_page_row_line')
    )
    with op.batch_alter_table('page_rows', schema=None) as batch_op:
        batch_op.create_index('ix_page_rows_customer_id', ['customer_id'], unique=False)
        batch_op.create_index('ix_page_rows_page_status', ['page_id', 'status'], unique=False)



def downgrade() -> None:
    """Downgrade schema."""
    # Reviewed by hand: creates only new tables; existing tables untouched.
    with op.batch_alter_table('page_rows', schema=None) as batch_op:
        batch_op.drop_index('ix_page_rows_page_status')
        batch_op.drop_index('ix_page_rows_customer_id')

    op.drop_table('page_rows')
    with op.batch_alter_table('audit_reports', schema=None) as batch_op:
        batch_op.drop_index('ix_audit_reports_import')

    op.drop_table('audit_reports')
    with op.batch_alter_table('pages', schema=None) as batch_op:
        batch_op.drop_index('ix_pages_status')
        batch_op.drop_index('ix_pages_import_batch_id')
        batch_op.drop_index('ix_pages_image_sha256')
        batch_op.drop_index('ix_pages_created_at')

    op.drop_table('pages')
    op.drop_table('import_batches')
