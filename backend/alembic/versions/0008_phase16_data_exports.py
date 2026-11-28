"""Add export_history audit table for Phase 16 structured data exports.

Revision ID: 0008_phase16_exports
Revises: 0007_phase15_search
Create Date: 2026-11-28 12:15:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0008_phase16_exports'
down_revision: Union[str, None] = '0007_phase15_search'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'export_history',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('export_format', sa.String(length=20), nullable=False),
        sa.Column('export_scope', sa.String(length=30), nullable=False),
        sa.Column('status', sa.String(length=30), server_default='completed', nullable=False),
        sa.Column('requested_documents', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('exported_documents', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('exported_records', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('download_filename', sa.String(length=255), nullable=True),
        sa.Column('failure_reason', sa.String(length=500), nullable=True),
        sa.Column('options_summary', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        mysql_charset='utf8mb4',
        mysql_collate='utf8mb4_unicode_ci',
    )
    op.create_index(op.f('ix_export_history_id'), 'export_history', ['id'], unique=False)
    op.create_index(op.f('ix_export_history_user_id'), 'export_history', ['user_id'], unique=False)
    op.create_index(op.f('ix_export_history_export_format'), 'export_history', ['export_format'], unique=False)
    op.create_index(op.f('ix_export_history_export_scope'), 'export_history', ['export_scope'], unique=False)
    op.create_index(op.f('ix_export_history_status'), 'export_history', ['status'], unique=False)


def downgrade() -> None:
    op.drop_table('export_history')
