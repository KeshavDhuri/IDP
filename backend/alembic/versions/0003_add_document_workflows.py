"""Add document_workflows and workflow_history tables for Phase 10 workflows.

Revision ID: 0003_doc_workflows
Revises: 0002_doc_classifications
Create Date: 2026-11-27 10:52:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0003_doc_workflows'
down_revision: Union[str, None] = '0002_doc_classifications'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'document_workflows',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('workflow_status', sa.String(length=50), server_default='pending', nullable=False),
        sa.Column('assigned_queue', sa.String(length=100), server_default='Manual Review', nullable=False),
        sa.Column('routing_reason', sa.Text(), nullable=True),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('is_manually_reviewed', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('reviewed_by', sa.Integer(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('workflow_metadata', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        mysql_charset='utf8mb4',
        mysql_collate='utf8mb4_unicode_ci',
    )
    op.create_index(op.f('ix_document_workflows_id'), 'document_workflows', ['id'], unique=False)
    op.create_index(op.f('ix_document_workflows_document_id'), 'document_workflows', ['document_id'], unique=True)
    op.create_index(op.f('ix_document_workflows_user_id'), 'document_workflows', ['user_id'], unique=False)
    op.create_index(op.f('ix_document_workflows_workflow_status'), 'document_workflows', ['workflow_status'], unique=False)
    op.create_index(op.f('ix_document_workflows_assigned_queue'), 'document_workflows', ['assigned_queue'], unique=False)

    op.create_table(
        'workflow_history',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('workflow_id', sa.Integer(), nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('action', sa.String(length=100), nullable=False),
        sa.Column('previous_status', sa.String(length=50), nullable=True),
        sa.Column('new_status', sa.String(length=50), nullable=False),
        sa.Column('previous_queue', sa.String(length=100), nullable=True),
        sa.Column('new_queue', sa.String(length=100), nullable=True),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('event_metadata', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['workflow_id'], ['document_workflows.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        mysql_charset='utf8mb4',
        mysql_collate='utf8mb4_unicode_ci',
    )
    op.create_index(op.f('ix_workflow_history_id'), 'workflow_history', ['id'], unique=False)
    op.create_index(op.f('ix_workflow_history_workflow_id'), 'workflow_history', ['workflow_id'], unique=False)
    op.create_index(op.f('ix_workflow_history_document_id'), 'workflow_history', ['document_id'], unique=False)
    op.create_index(op.f('ix_workflow_history_user_id'), 'workflow_history', ['user_id'], unique=False)
    op.create_index(op.f('ix_workflow_history_action'), 'workflow_history', ['action'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_workflow_history_action'), table_name='workflow_history')
    op.drop_index(op.f('ix_workflow_history_user_id'), table_name='workflow_history')
    op.drop_index(op.f('ix_workflow_history_document_id'), table_name='workflow_history')
    op.drop_index(op.f('ix_workflow_history_workflow_id'), table_name='workflow_history')
    op.drop_index(op.f('ix_workflow_history_id'), table_name='workflow_history')
    op.drop_table('workflow_history')

    op.drop_index(op.f('ix_document_workflows_assigned_queue'), table_name='document_workflows')
    op.drop_index(op.f('ix_document_workflows_workflow_status'), table_name='document_workflows')
    op.drop_index(op.f('ix_document_workflows_user_id'), table_name='document_workflows')
    op.drop_index(op.f('ix_document_workflows_document_id'), table_name='document_workflows')
    op.drop_index(op.f('ix_document_workflows_id'), table_name='document_workflows')
    op.drop_table('document_workflows')

