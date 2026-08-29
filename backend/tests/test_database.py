"""
Integration and Unit Tests for MySQL Database, SQLAlchemy 2.0 ORM Models, and Relationships.
"""
import uuid
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.session import engine, SessionLocal, get_db
from app.models import (
    Base,
    User,
    Document,
    DocumentExtraction,
    ExtractedField,
    ProcessingLog,
)


@pytest.fixture(scope="function")
def db_session():
    """
    Provides a transactional database session for tests with automatic rollback/cleanup.
    """
    session: Session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def test_mysql_server_connectivity():
    """Verify that SQLAlchemy engine connects directly to MySQL 8.0 server."""
    with engine.connect() as conn:
        result = conn.execute(text("SELECT 1;")).scalar()
        assert result == 1


def test_mysql_version_is_8():
    """Verify that MySQL server version is 8.x."""
    with engine.connect() as conn:
        version = conn.execute(text("SELECT VERSION();")).scalar()
        assert "8." in version or "8.0" in version


def test_get_db_generator():
    """Verify that get_db yields an active SQLAlchemy session and closes cleanly."""
    gen = get_db()
    session = next(gen)
    assert isinstance(session, Session)
    assert session.is_active
    with pytest.raises(StopIteration):
        next(gen)


def test_models_metadata_registered():
    """Verify that all 5 models are properly registered in SQLAlchemy Base.metadata."""
    table_names = set(Base.metadata.tables.keys())
    expected_tables = {
        "users",
        "documents",
        "document_extractions",
        "extracted_fields",
        "processing_logs",
    }
    assert expected_tables.issubset(table_names)


def test_user_creation_and_query(db_session: Session):
    """Verify basic insert, commit, and query for User model."""
    unique_email = f"test_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=unique_email,
        hashed_password="mock_hashed_password_hash_123",
        full_name="Test User",
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assert user.id is not None
    assert user.email == unique_email
    assert user.is_active is True
    assert user.created_at is not None

    # Query back
    fetched = db_session.query(User).filter_by(email=unique_email).first()
    assert fetched is not None
    assert fetched.id == user.id

    # Cleanup
    db_session.delete(user)
    db_session.commit()


def test_user_unique_email_constraint(db_session: Session):
    """Verify that inserting duplicate emails raises an IntegrityError."""
    unique_email = f"duplicate_{uuid.uuid4().hex[:8]}@example.com"
    user1 = User(
        email=unique_email,
        hashed_password="mock_hashed_password_1",
        full_name="User One",
    )
    user2 = User(
        email=unique_email,
        hashed_password="mock_hashed_password_2",
        full_name="User Two",
    )
    db_session.add(user1)
    db_session.commit()

    db_session.add(user2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Cleanup user1
    db_session.query(User).filter_by(email=unique_email).delete()
    db_session.commit()


def test_document_user_relationship(db_session: Session):
    """Verify User -> Document relationship and foreign key linkage."""
    unique_email = f"doc_owner_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=unique_email,
        hashed_password="mock_password",
        full_name="Document Owner",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    doc = Document(
        user_id=user.id,
        filename="invoice_sample.pdf",
        stored_filename=f"inv_{uuid.uuid4().hex}.pdf",
        file_path="/storage/uploads/inv.pdf",
        file_size=102400,
        mime_type="application/pdf",
        status="uploaded",
        document_type="invoice",
        classification_confidence=0.98,
    )
    db_session.add(doc)
    db_session.commit()
    db_session.refresh(doc)

    assert doc.id is not None
    assert doc.user_id == user.id
    assert doc.user.email == unique_email
    assert len(user.documents) == 1
    assert user.documents[0].filename == "invoice_sample.pdf"

    # Cleanup (deleting user cascades to document)
    db_session.delete(user)
    db_session.commit()

    # Verify document was deleted by cascade
    assert db_session.query(Document).filter_by(id=doc.id).first() is None


def test_document_extractions_and_fields_cascade(db_session: Session):
    """Verify Document -> Extraction -> ExtractedFields & Logs relationship and cascade."""
    unique_email = f"pipeline_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=unique_email,
        hashed_password="mock_password",
        full_name="Pipeline User",
    )
    db_session.add(user)
    db_session.commit()

    doc = Document(
        user_id=user.id,
        filename="receipt.png",
        stored_filename=f"receipt_{uuid.uuid4().hex}.png",
        file_path="/storage/uploads/receipt.png",
        file_size=51200,
        mime_type="image/png",
        status="completed",
        document_type="receipt",
        classification_confidence=0.95,
    )
    db_session.add(doc)
    db_session.commit()

    # Add extraction
    extraction = DocumentExtraction(
        document_id=doc.id,
        raw_text="Total: $120.50\nDate: 2026-08-22\nVendor: Acme Store",
        extraction_method="hybrid",
        processing_time_ms=145.2,
    )
    db_session.add(extraction)
    db_session.commit()
    db_session.refresh(extraction)

    # Add extracted fields
    field1 = ExtractedField(
        extraction_id=extraction.id,
        field_name="total_amount",
        field_value="120.50",
        original_value="$120.50",
        confidence_score=0.99,
        is_validated=True,
    )
    field2 = ExtractedField(
        extraction_id=extraction.id,
        field_name="vendor_name",
        field_value="Acme Store",
        original_value="Acme Store",
        confidence_score=0.96,
        is_validated=False,
    )
    db_session.add_all([field1, field2])

    # Add processing log
    log = ProcessingLog(
        document_id=doc.id,
        stage="ocr",
        status="success",
        message="OCR text extracted successfully",
        execution_time_ms=85.4,
    )
    db_session.add(log)
    db_session.commit()

    # Query and assert relationships
    db_session.refresh(doc)
    assert len(doc.extractions) == 1
    assert len(doc.logs) == 1
    assert len(doc.extractions[0].fields) == 2

    extraction_id = extraction.id
    field1_id = field1.id
    log_id = log.id

    # Cascade delete on Document deletion
    db_session.delete(doc)
    db_session.commit()

    # Verify all child records were deleted by cascade
    assert db_session.query(DocumentExtraction).filter_by(id=extraction_id).first() is None
    assert db_session.query(ExtractedField).filter_by(id=field1_id).first() is None
    assert db_session.query(ProcessingLog).filter_by(id=log_id).first() is None

    # Cleanup user
    db_session.delete(user)
    db_session.commit()
