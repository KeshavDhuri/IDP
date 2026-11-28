"""Extend extracted_fields with structured JSON, provenance, and sensitivity columns.

Revision ID: 0005_phase12_extraction
Revises: 0004_analytics_indexes
Create Date: 2026-11-27 11:28:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0005_phase12_extraction'
down_revision: Union[str, None] = '0004_analytics_indexes'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'extracted_fields',
        sa.Column('field_type', sa.String(length=30), server_default='scalar', nullable=False),
    )
    op.add_column(
        'extracted_fields',
        sa.Column('structured_value', sa.JSON(), nullable=True),
    )
    op.add_column(
        'extracted_fields',
        sa.Column('source_page', sa.Integer(), nullable=True),
    )
    op.add_column(
        'extracted_fields',
        sa.Column('source_snippet', sa.Text(), nullable=True),
    )
    op.add_column(
        'extracted_fields',
        sa.Column('extraction_method', sa.String(length=50), server_default='rule_based', nullable=False),
    )
    op.add_column(
        'extracted_fields',
        sa.Column('is_sensitive', sa.Boolean(), server_default=sa.text('0'), nullable=False),
    )


def downgrade() -> None:
    op.drop_column('extracted_fields', 'is_sensitive')
    op.drop_column('extracted_fields', 'extraction_method')
    op.drop_column('extracted_fields', 'source_snippet')
    op.drop_column('extracted_fields', 'source_page')
    op.drop_column('extracted_fields', 'structured_value')
    op.drop_column('extracted_fields', 'field_type')

