"""Add document_classifications table for Phase 9 classification.

Revision ID: 0002_add_document_classifications
Revises: 0001_initial_idp_schema
Create Date: 2026-11-27 10:40:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0002_doc_classifications'
down_revision: Union[str, None] = '0001_initial_idp_schema'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'document_classifications',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=False),
        sa.Column('document_type', sa.String(length=50), nullable=False),
        sa.Column('predicted_document_type', sa.String(length=50), nullable=True),
        sa.Column('confidence_score', sa.Float(), nullable=False),
        sa.Column('matched_keywords', sa.JSON(), nullable=False),
        sa.Column('classification_reason', sa.Text(), nullable=True),
        sa.Column('needs_review', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('is_manually_reviewed', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('processing_time_ms', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        mysql_charset='utf8mb4',
        mysql_collate='utf8mb4_unicode_ci',
    )
    op.create_index(op.f('ix_document_classifications_id'), 'document_classifications', ['id'], unique=False)
    op.create_index(op.f('ix_document_classifications_document_id'), 'document_classifications', ['document_id'], unique=True)
    op.create_index(op.f('ix_document_classifications_document_type'), 'document_classifications', ['document_type'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_document_classifications_document_type'), table_name='document_classifications')
    op.drop_index(op.f('ix_document_classifications_document_id'), table_name='document_classifications')
    op.drop_index(op.f('ix_document_classifications_id'), table_name='document_classifications')
    op.drop_table('document_classifications')
