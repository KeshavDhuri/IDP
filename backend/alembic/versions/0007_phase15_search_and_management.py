"""Add Phase 15 management columns, composite indexes, FULLTEXT search index, and storage cleanup table.

Revision ID: 0007_phase15_search
Revises: 0006_phase14_jobs
Create Date: 2026-11-28 11:45:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = '0007_phase15_search'
down_revision: Union[str, None] = '0006_phase14_jobs'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Extend documents table with display_name, is_archived, and archived_at
    op.add_column(
        'documents',
        sa.Column('display_name', sa.String(length=255), nullable=True),
    )
    op.add_column(
        'documents',
        sa.Column('is_archived', sa.Boolean(), server_default=sa.text('0'), nullable=False),
    )
    op.add_column(
        'documents',
        sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(op.f('ix_documents_is_archived'), 'documents', ['is_archived'], unique=False)
    op.create_index(
        'ix_documents_user_archived_created',
        'documents',
        ['user_id', 'is_archived', 'created_at'],
        unique=False,
    )
    op.create_index(
        'ix_documents_user_archived_updated',
        'documents',
        ['user_id', 'is_archived', 'updated_at'],
        unique=False,
    )
    op.create_index(
        'ix_documents_user_archived_type',
        'documents',
        ['user_id', 'is_archived', 'document_type'],
        unique=False,
    )
    op.create_index(
        'ix_documents_user_archived_status',
        'documents',
        ['user_id', 'is_archived', 'status'],
        unique=False,
    )

    # 2. Composite index on extracted_fields for validation/edit/sensitivity existence filters
    op.create_index(
        'ix_extracted_fields_ext_flags',
        'extracted_fields',
        ['extraction_id', 'is_validated', 'is_edited', 'is_sensitive'],
        unique=False,
    )

    # 3. Privacy-safe derived search index table with MySQL FULLTEXT indexes
    op.create_table(
        'document_search_indexes',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('metadata_text', sa.Text(), nullable=False),
        sa.Column('fields_text', sa.Text(), nullable=False),
        sa.Column('sanitized_text', mysql.MEDIUMTEXT(), nullable=True),
        sa.Column('source_signature', sa.String(length=64), nullable=True),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('document_id', name='uq_document_search_indexes_document_id'),
        mysql_charset='utf8mb4',
        mysql_collate='utf8mb4_unicode_ci',
    )
    op.create_index(op.f('ix_document_search_indexes_id'), 'document_search_indexes', ['id'], unique=False)
    op.create_index(op.f('ix_document_search_indexes_user_id'), 'document_search_indexes', ['user_id'], unique=False)
    op.execute(
        "CREATE FULLTEXT INDEX ft_doc_search_sanitized ON document_search_indexes (sanitized_text)"
    )
    op.execute(
        "CREATE FULLTEXT INDEX ft_doc_search_fields ON document_search_indexes (fields_text)"
    )

    # 4. Durable storage cleanup queue for safe compensating filesystem deletion
    op.create_table(
        'storage_cleanup_tasks',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('document_id_ref', sa.Integer(), nullable=False),
        sa.Column('user_id_ref', sa.Integer(), nullable=False),
        sa.Column('stored_filename', sa.String(length=255), nullable=False),
        sa.Column('file_path', sa.String(length=512), nullable=False),
        sa.Column('status', sa.String(length=30), server_default='pending', nullable=False),
        sa.Column('attempt_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('last_error', sa.String(length=500), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        mysql_charset='utf8mb4',
        mysql_collate='utf8mb4_unicode_ci',
    )
    op.create_index(op.f('ix_storage_cleanup_tasks_id'), 'storage_cleanup_tasks', ['id'], unique=False)
    op.create_index(op.f('ix_storage_cleanup_tasks_document_id_ref'), 'storage_cleanup_tasks', ['document_id_ref'], unique=False)
    op.create_index(op.f('ix_storage_cleanup_tasks_user_id_ref'), 'storage_cleanup_tasks', ['user_id_ref'], unique=False)
    op.create_index(op.f('ix_storage_cleanup_tasks_status'), 'storage_cleanup_tasks', ['status'], unique=False)


def downgrade() -> None:
    op.drop_table('storage_cleanup_tasks')
    op.drop_table('document_search_indexes')
    op.drop_index('ix_extracted_fields_ext_flags', table_name='extracted_fields')
    op.drop_index('ix_documents_user_archived_status', table_name='documents')
    op.drop_index('ix_documents_user_archived_type', table_name='documents')
    op.drop_index('ix_documents_user_archived_updated', table_name='documents')
    op.drop_index('ix_documents_user_archived_created', table_name='documents')
    op.drop_index(op.f('ix_documents_is_archived'), table_name='documents')
    op.drop_column('documents', 'archived_at')
    op.drop_column('documents', 'is_archived')
    op.drop_column('documents', 'display_name')
