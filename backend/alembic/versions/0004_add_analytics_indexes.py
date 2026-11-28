"""Add composite indexes to support Phase 11 tenant-scoped date analytics queries.

Revision ID: 0004_analytics_indexes
Revises: 0003_doc_workflows
Create Date: 2026-11-27 11:15:00.000000

"""
from typing import Sequence, Union
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0004_analytics_indexes'
down_revision: Union[str, None] = '0003_doc_workflows'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        'ix_documents_user_created_at',
        'documents',
        ['user_id', 'created_at'],
        unique=False,
    )
    op.create_index(
        'ix_processing_logs_doc_stage_created',
        'processing_logs',
        ['document_id', 'stage', 'created_at'],
        unique=False,
    )
    op.create_index(
        'ix_workflow_history_doc_action_created',
        'workflow_history',
        ['document_id', 'action', 'created_at'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_workflow_history_doc_action_created', table_name='workflow_history')
    op.drop_index('ix_processing_logs_doc_stage_created', table_name='processing_logs')
    op.drop_index('ix_documents_user_created_at', table_name='documents')

