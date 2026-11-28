"""Add processing_jobs and processing_job_stages tables for Phase 14 pipeline jobs.

Revision ID: 0006_phase14_jobs
Revises: 0005_phase12_extraction
Create Date: 2026-11-28 11:25:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0006_phase14_jobs'
down_revision: Union[str, None] = '0005_phase12_extraction'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'processing_jobs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=30), server_default='queued', nullable=False),
        sa.Column('active_lock_key', sa.String(length=64), nullable=True),
        sa.Column('current_stage', sa.String(length=60), server_default='queued', nullable=False),
        sa.Column('completed_stages', sa.JSON(), nullable=False),
        sa.Column('progress_percentage', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('requested_extraction_mode', sa.String(length=30), server_default='rule_based', nullable=False),
        sa.Column('executed_extraction_mode', sa.String(length=50), nullable=True),
        sa.Column('processing_options', sa.JSON(), nullable=False),
        sa.Column('attempt_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('max_attempts', sa.Integer(), server_default=sa.text('3'), nullable=False),
        sa.Column('error_code', sa.String(length=80), nullable=True),
        sa.Column('error_message', sa.String(length=1000), nullable=True),
        sa.Column('worker_id', sa.String(length=120), nullable=True),
        sa.Column('heartbeat_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('lease_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('next_retry_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('cancellation_requested', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('active_lock_key', name='uq_processing_jobs_active_lock_key'),
        mysql_charset='utf8mb4',
        mysql_collate='utf8mb4_unicode_ci',
    )
    op.create_index(op.f('ix_processing_jobs_id'), 'processing_jobs', ['id'], unique=False)
    op.create_index(op.f('ix_processing_jobs_document_id'), 'processing_jobs', ['document_id'], unique=False)
    op.create_index(op.f('ix_processing_jobs_user_id'), 'processing_jobs', ['user_id'], unique=False)
    op.create_index(op.f('ix_processing_jobs_status'), 'processing_jobs', ['status'], unique=False)
    op.create_index(op.f('ix_processing_jobs_worker_id'), 'processing_jobs', ['worker_id'], unique=False)
    op.create_index(op.f('ix_processing_jobs_lease_expires_at'), 'processing_jobs', ['lease_expires_at'], unique=False)
    op.create_index(op.f('ix_processing_jobs_next_retry_at'), 'processing_jobs', ['next_retry_at'], unique=False)

    op.create_table(
        'processing_job_stages',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('job_id', sa.Integer(), nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=False),
        sa.Column('attempt_number', sa.Integer(), server_default=sa.text('1'), nullable=False),
        sa.Column('stage_name', sa.String(length=60), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('message', sa.Text(), nullable=True),
        sa.Column('duration_ms', sa.Float(), nullable=True),
        sa.Column('stage_metadata', sa.JSON(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['job_id'], ['processing_jobs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        mysql_charset='utf8mb4',
        mysql_collate='utf8mb4_unicode_ci',
    )
    op.create_index(op.f('ix_processing_job_stages_id'), 'processing_job_stages', ['id'], unique=False)
    op.create_index(op.f('ix_processing_job_stages_job_id'), 'processing_job_stages', ['job_id'], unique=False)
    op.create_index(op.f('ix_processing_job_stages_document_id'), 'processing_job_stages', ['document_id'], unique=False)
    op.create_index(op.f('ix_processing_job_stages_stage_name'), 'processing_job_stages', ['stage_name'], unique=False)
    op.create_index(op.f('ix_processing_job_stages_status'), 'processing_job_stages', ['status'], unique=False)


def downgrade() -> None:
    # Dropping tables directly removes FK constraints and all secondary indexes cleanly in MySQL 8.0
    op.drop_table('processing_job_stages')
    op.drop_table('processing_jobs')
