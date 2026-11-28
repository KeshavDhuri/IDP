"""
Privacy-Safe Search Indexing & Advanced Query Engine (Phase 15).

Responsibilities:
- Maintains `DocumentSearchIndex` derived representations using PII redaction from
  `app.processors.ai.privacy` and strict exclusion of `ExtractedField.is_sensitive=True` rows.
- Parses free-text and validated `prefix:value` syntax without raw SQL interpolation.
- Combines MySQL FULLTEXT boolean search (`MATCH ... AGAINST`) for >=3 char non-stopword
  tokens with parameterized `LIKE` fallbacks for short terms, punctuation, identifiers, and
  JSON structured values.
- Executes composable filters (document, classification, extraction, workflow, latest job),
  deterministic null-safe sorting, duplicate-free pagination, and safe snippet generation.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import and_, case, exists, func, literal, or_, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ValidationException
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.job import ProcessingJob
from app.models.search import DocumentSearchIndex
from app.models.workflow import DocumentWorkflow
from app.processors.ai.privacy import (
    AADHAAR_STANDALONE_RE,
    PAN_STANDALONE_RE,
    SSN_STANDALONE_RE,
    redact_sensitive_text,
)
from app.processors.extraction import locate_source_page
from app.schemas.document import SearchMatchMetadata
from app.services.job_service import ACTIVE_JOB_STATUSES, SUPPORTED_JOB_STATUSES

logger = logging.getLogger("idp.services.search")
settings = get_settings()

MAX_SEARCH_QUERY_LENGTH = 250
MAX_PARSED_TOKENS = 10
MAX_PAGE_LIMIT = 100

ALLOWED_SEARCH_SCOPES = {"all", "filename", "text", "fields"}
ALLOWED_ARCHIVE_FILTERS = {"active", "archived", "all"}
ALLOWED_SORT_FIELDS = {
    "created_at",
    "updated_at",
    "filename",
    "file_size",
    "document_type",
    "classification_confidence",
    "status",
    "workflow_status",
    "relevance",
}
ALLOWED_SORT_ORDERS = {"asc", "desc"}
ALLOWED_FILE_FORMATS = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}

METADATA_QUALIFIERS = {
    "filename",
    "name",
    "type",
    "category",
    "status",
    "workflow",
    "workflow_status",
    "queue",
    "assigned_queue",
    "ext",
    "format",
    "field",
}

SENSITIVE_FIELD_NAMES = {
    "aadhaar",
    "aadhaar_number",
    "pan",
    "pan_number",
    "passport",
    "passport_number",
    "ssn",
    "social_security_number",
    "account_number",
    "bank_account_number",
    "card_number",
    "credit_card",
    "debit_card",
    "routing_number",
    "iban",
    "license_number",
    "licence_number",
    "national_id",
    "id_number",
    "tax_id",
}

# Token-bounded inline pattern catching single-token labeled IDs/accounts before trailing labels
INLINE_LABELED_SENSITIVE_RE = re.compile(
    r"(\b(?:passport|licen[cs]e|aadhaar|pan|ssn|tax\s*id|national\s*id|id\s*(?:no\.?|number)|"
    r"account|a/c|iban|routing|card)\s*(?:no\.?|number|#)?\s*[:\-]\s*)([A-Z0-9*X\-]{4,24})",
    re.IGNORECASE,
)

# InnoDB common default stopwords (for deciding when FULLTEXT alone would drop a token)
INNODB_STOPWORDS = {
    "a", "about", "an", "are", "as", "at", "be", "by", "com", "de", "en", "for",
    "from", "how", "i", "in", "is", "it", "la", "of", "on", "or", "that", "the",
    "this", "to", "was", "what", "when", "where", "who", "will", "with", "www",
}

FIELD_QUALIFIER_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
TOKEN_RE = re.compile(r'([a-zA-Z][a-zA-Z0-9_]{1,63}:"[^"]*"|[a-zA-Z][a-zA-Z0-9_]{1,63}:[^\s]+|"[^"]+"|[^\s]+)')


@dataclass(frozen=True)
class SearchToken:
    """Validated unit parsed from user search input."""
    kind: str  # "free_text" | "metadata" | "field_value" | "field_name" | "sensitive_blocked"
    key: Optional[str]
    value: str


@dataclass(frozen=True)
class ParsedSearchQuery:
    """Normalized, bounded representation of a user search query."""
    normalized_query: str
    tokens: List[SearchToken] = field(default_factory=list)
    highlight_terms: List[str] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not self.tokens


def escape_like(value: str) -> str:
    """Escapes SQL LIKE wildcards (`\\`, `%`, `_`) safely."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _parse_iso_datetime(value: str, *, is_end: bool = False) -> datetime:
    raw = (value or "").strip()
    if not raw:
        raise ValidationException(message="Date filter value cannot be empty.")
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        try:
            d = datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValidationException(
                message=f"Invalid date '{value}'. Expected YYYY-MM-DD or ISO-8601."
            ) from exc
        return datetime.combine(d, time.max if is_end else time.min)

    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValidationException(
            message=f"Invalid datetime '{value}'. Expected YYYY-MM-DD or ISO-8601."
        ) from exc
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def sanitize_text_for_search(
    raw_text: Optional[str],
    sensitive_raw_values: Optional[List[str]] = None,
) -> str:
    """
    Produces a PII-sanitized text representation safe for indexing and snippets.
    Never returns unredacted SSN, Aadhaar, PAN, passport, account, or card identifiers.
    """
    if not raw_text:
        return ""

    # First catch compact inline labeled tokens so multi-column single lines stay redacted accurately
    cleaned = INLINE_LABELED_SENSITIVE_RE.sub(r"\1[REDACTED_IDENTIFIER]", raw_text)
    cleaned, _ = redact_sensitive_text(cleaned)

    # Also scrub any exact unmasked values originating from sensitive fields
    if sensitive_raw_values:
        for secret in sensitive_raw_values:
            val = (secret or "").strip()
            if len(val) >= 4 and "*" not in val and "[REDACTED" not in val:
                cleaned = re.sub(re.escape(val), "[REDACTED_IDENTIFIER]", cleaned, flags=re.IGNORECASE)

    # Collapse excessive blank runs while preserving page markers & readable line flow
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _flatten_structured_value(val: Any) -> str:
    """Extracts readable searchable strings from safe non-sensitive nested JSON."""
    if val is None:
        return ""
    if isinstance(val, (str, int, float, bool)):
        return str(val)
    if isinstance(val, list):
        parts = [_flatten_structured_value(item) for item in val]
        return " ".join(p for p in parts if p)
    if isinstance(val, dict):
        parts = []
        for k, v in val.items():
            key_str = str(k).strip().lower()
            if key_str in SENSITIVE_FIELD_NAMES:
                continue
            flat_v = _flatten_structured_value(v)
            if flat_v:
                parts.append(f"{k}: {flat_v}")
        return " ".join(parts)
    return ""


def parse_search_query(raw_query: Optional[str]) -> ParsedSearchQuery:
    """
    Parses and validates free-text & qualifier-based search queries cleanly.
    Supported qualifiers:
      - Metadata: filename:, name:, type:, category:, status:, workflow:, workflow_status:, queue:, assigned_queue:, ext:, format:
      - Fields: field:<name>, or <field_name>:<value> (e.g., invoice_number:INV-2026-001, skills:SQL)
    """
    if raw_query is None:
        return ParsedSearchQuery(normalized_query="")

    normalized = re.sub(r"\s+", " ", raw_query).strip()
    if not normalized:
        return ParsedSearchQuery(normalized_query="")
    if len(normalized) > MAX_SEARCH_QUERY_LENGTH:
        raise ValidationException(
            message=f"Search query exceeds maximum length of {MAX_SEARCH_QUERY_LENGTH} characters.",
            details={"max_length": MAX_SEARCH_QUERY_LENGTH},
        )

    matches = TOKEN_RE.findall(normalized)
    tokens: List[SearchToken] = []
    highlights: List[str] = []

    for raw_tok in matches[:MAX_PARSED_TOKENS]:
        if ":" in raw_tok and not raw_tok.startswith('"'):
            prefix_part, rest_part = raw_tok.split(":", 1)
            key_lower = prefix_part.strip().lower()
            val_clean = rest_part.strip()
            if val_clean.startswith('"') and val_clean.endswith('"') and len(val_clean) >= 2:
                val_clean = val_clean[1:-1].strip()

            if not val_clean:
                continue

            if key_lower in SENSITIVE_FIELD_NAMES:
                # Explicitly block value inference on protected identifier keys
                tokens.append(SearchToken(kind="sensitive_blocked", key=key_lower, value=val_clean))
                continue

            if key_lower in METADATA_QUALIFIERS:
                if key_lower == "field":
                    tokens.append(SearchToken(kind="field_name", key="field", value=val_clean))
                else:
                    canonical_key = {
                        "name": "filename",
                        "category": "type",
                        "workflow_status": "workflow",
                        "assigned_queue": "queue",
                        "format": "ext",
                    }.get(key_lower, key_lower)
                    tokens.append(SearchToken(kind="metadata", key=canonical_key, value=val_clean))
                highlights.append(val_clean)
                continue

            if FIELD_QUALIFIER_NAME_RE.match(key_lower):
                tokens.append(SearchToken(kind="field_value", key=key_lower, value=val_clean))
                highlights.append(val_clean)
                continue

        # Ordinary free text or quoted phrase
        phrase = raw_tok
        if phrase.startswith('"') and phrase.endswith('"') and len(phrase) >= 2:
            phrase = phrase[1:-1].strip()
        if phrase:
            if (
                SSN_STANDALONE_RE.fullmatch(phrase)
                or PAN_STANDALONE_RE.fullmatch(phrase)
                or AADHAAR_STANDALONE_RE.fullmatch(phrase)
            ):
                tokens.append(SearchToken(kind="sensitive_blocked", key=None, value=phrase))
                continue
            tokens.append(SearchToken(kind="free_text", key=None, value=phrase))
            highlights.append(phrase)

    dedup_highlights = list(dict.fromkeys(h for h in highlights if h))
    return ParsedSearchQuery(
        normalized_query=normalized,
        tokens=tokens,
        highlight_terms=dedup_highlights,
    )


def _can_use_fulltext_token(term: str) -> Optional[str]:
    """
    Returns an InnoDB FULLTEXT boolean token (`+<alnum>*`) iff `term` is safe
    for `MATCH ... AGAINST` (single clean alphanumeric token >= 3 chars, non-stopword,
    no special punctuation/delimiters). Returns None when LIKE fallback must handle it.
    """
    cleaned = term.strip()
    if len(cleaned) < 3:
        return None
    if not re.fullmatch(r"[A-Za-z0-9]+", cleaned):
        return None
    if cleaned.lower() in INNODB_STOPWORDS:
        return None
    return f"+{cleaned}*"


class DocumentSearchService:
    """
    Synchronizes privacy-safe search index entries and executes Phase 15
    server-side search, filtering, sorting, and pagination queries.
    """

    def build_index_payload(self, db: Session, document: Document) -> Tuple[str, str, str, str]:
        """Builds `(metadata_text, fields_text, sanitized_text, source_signature)` for `document`."""
        ext_suffix = ""
        if "." in (document.filename or ""):
            ext_suffix = document.filename.rsplit(".", 1)[-1].lower()

        cls_rec = (
            db.query(DocumentClassification)
            .filter(DocumentClassification.document_id == document.id)
            .first()
        )
        wf_rec = (
            db.query(DocumentWorkflow)
            .filter(DocumentWorkflow.document_id == document.id)
            .first()
        )
        latest_ext = (
            db.query(DocumentExtraction)
            .filter(DocumentExtraction.document_id == document.id)
            .order_by(DocumentExtraction.id.desc())
            .first()
        )

        meta_parts = [
            document.display_name or "",
            document.filename or "",
            document.document_type or "",
            document.status or "",
            ext_suffix,
            document.mime_type or "",
            wf_rec.assigned_queue if wf_rec else "",
            wf_rec.workflow_status if wf_rec else "",
        ]
        if cls_rec and cls_rec.matched_keywords:
            meta_parts.extend(str(k) for k in cls_rec.matched_keywords if k)
        metadata_text = " | ".join(p.strip() for p in meta_parts if p and str(p).strip())
        metadata_text = sanitize_text_for_search(metadata_text)

        field_parts: List[str] = []
        sensitive_secrets: List[str] = []
        if latest_ext is not None:
            fields = (
                db.query(ExtractedField)
                .filter(ExtractedField.extraction_id == latest_ext.id)
                .order_by(ExtractedField.id.asc())
                .all()
            )
            for f in fields:
                fname_lower = (f.field_name or "").strip().lower()
                doc_cat_lower = (document.document_type or "").strip().lower()
                is_sens_field = (
                    f.is_sensitive
                    or fname_lower in SENSITIVE_FIELD_NAMES
                    or (doc_cat_lower == "identity_document" and fname_lower == "document_number")
                )
                if is_sens_field:
                    if f.original_value:
                        sensitive_secrets.append(f.original_value)
                    # Do NOT index masked digits/values of sensitive fields
                    continue
                val_str = (f.field_value or "").strip()
                struct_str = _flatten_structured_value(f.structured_value)
                combined_v = " ".join(p for p in (val_str, struct_str) if p)
                if combined_v:
                    field_parts.append(f"{f.field_name}: {combined_v}")
                else:
                    field_parts.append(f.field_name)

        fields_text = " | ".join(field_parts)
        raw_text_src = latest_ext.raw_text if latest_ext else ""
        sanitized_text = sanitize_text_for_search(raw_text_src, sensitive_secrets)

        sig_src = json.dumps(
            {
                "fn": document.filename,
                "dn": document.display_name,
                "st": document.status,
                "dt": document.document_type,
                "wf": wf_rec.workflow_status if wf_rec else None,
                "q": wf_rec.assigned_queue if wf_rec else None,
                "mt": metadata_text,
                "ft": fields_text,
                "th": hashlib.sha256(sanitized_text.encode("utf-8")).hexdigest(),
            },
            sort_keys=True,
        )
        source_signature = hashlib.sha256(sig_src.encode("utf-8")).hexdigest()
        return metadata_text, fields_text, sanitized_text, source_signature

    def sync_document_index(self, db: Session, document_id: int, *, commit: bool = True) -> Optional[DocumentSearchIndex]:
        """Creates or updates the derived `DocumentSearchIndex` row for `document_id`."""
        document = db.query(Document).filter(Document.id == document_id).first()
        if not document:
            return None

        metadata_text, fields_text, sanitized_text, sig = self.build_index_payload(db, document)
        idx_row = (
            db.query(DocumentSearchIndex)
            .filter(DocumentSearchIndex.document_id == document.id)
            .first()
        )
        if idx_row is None:
            try:
                with db.begin_nested():
                    idx_row = DocumentSearchIndex(
                        document_id=document.id,
                        user_id=document.user_id,
                        metadata_text=metadata_text,
                        fields_text=fields_text,
                        sanitized_text=sanitized_text,
                        source_signature=sig,
                    )
                    db.add(idx_row)
                    db.flush()
            except Exception:
                # Concurrent transaction created index row first; update idempotently
                idx_row = (
                    db.query(DocumentSearchIndex)
                    .filter(DocumentSearchIndex.document_id == document.id)
                    .first()
                )
                if idx_row is not None:
                    idx_row.metadata_text = metadata_text
                    idx_row.fields_text = fields_text
                    idx_row.sanitized_text = sanitized_text
                    idx_row.source_signature = sig
        elif idx_row.source_signature != sig:
            idx_row.metadata_text = metadata_text
            idx_row.fields_text = fields_text
            idx_row.sanitized_text = sanitized_text
            idx_row.source_signature = sig

        if commit:
            db.commit()
            db.refresh(idx_row)
        else:
            db.flush()
        return idx_row

    def remove_document_index(self, db: Session, document_id: int) -> None:
        """Explicitly removes derived search index rows for `document_id`."""
        db.query(DocumentSearchIndex).filter(DocumentSearchIndex.document_id == document_id).delete(
            synchronize_session=False
        )

    def ensure_user_indexes_synced(
        self,
        db: Session,
        user_id: int,
        *,
        force_full_check: bool = False,
    ) -> int:
        """
        Incrementally synchronizes missing or stale `DocumentSearchIndex` entries.
        Uses a single indexed LEFT JOIN to skip already-synced documents during normal
        queries instead of rescanning and re-hashing the entire user corpus per search.
        Returns the count of index rows created or updated.
        """
        if force_full_check:
            docs = db.query(Document).filter(Document.user_id == user_id).all()
            if not docs:
                return 0
            doc_ids = [d.id for d in docs]
            existing_rows = {
                r.document_id: r
                for r in db.query(DocumentSearchIndex)
                .filter(DocumentSearchIndex.document_id.in_(doc_ids))
                .all()
            }
            updated_count = 0
            for doc in docs:
                existing = existing_rows.get(doc.id)
                if existing is None:
                    self.sync_document_index(db, doc.id, commit=False)
                    updated_count += 1
                    continue
                metadata_text, fields_text, sanitized_text, sig = self.build_index_payload(db, doc)
                if existing.source_signature != sig:
                    existing.metadata_text = metadata_text
                    existing.fields_text = fields_text
                    existing.sanitized_text = sanitized_text
                    existing.source_signature = sig
                    updated_count += 1
            if updated_count:
                db.commit()
            return updated_count

        stale_or_missing_ids = [
            r[0]
            for r in (
                db.query(Document.id)
                .outerjoin(DocumentSearchIndex, DocumentSearchIndex.document_id == Document.id)
                .filter(
                    Document.user_id == user_id,
                    or_(
                        DocumentSearchIndex.id.is_(None),
                        Document.updated_at > DocumentSearchIndex.updated_at,
                    ),
                )
                .all()
            )
        ]
        if not stale_or_missing_ids:
            return 0

        synced = 0
        for did in stale_or_missing_ids:
            if self.sync_document_index(db, did, commit=False) is not None:
                synced += 1
        if synced:
            db.commit()
        return synced

    def _build_token_predicate(
        self,
        token: SearchToken,
        search_scope: str,
        latest_ext_max_subq: Any,
    ) -> Any:
        """Constructs an SQLAlchemy parameterized predicate for a single parsed search token."""
        if token.kind == "sensitive_blocked":
            # Prevent querying/inferring sensitive fields
            return literal(False)

        like_val = f"%{escape_like(token.value)}%"
        lower_val = token.value.lower()

        if token.kind == "metadata":
            k = token.key
            if k == "filename":
                return or_(
                    Document.filename.like(like_val, escape="\\"),
                    Document.display_name.like(like_val, escape="\\"),
                )
            if k == "type":
                return Document.document_type.like(like_val, escape="\\")
            if k == "status":
                return Document.status.like(like_val, escape="\\")
            if k == "workflow":
                return DocumentWorkflow.workflow_status.like(like_val, escape="\\")
            if k == "queue":
                return DocumentWorkflow.assigned_queue.like(like_val, escape="\\")
            if k == "ext":
                fmt_clean = lower_val.lstrip(".")
                if fmt_clean in ALLOWED_FILE_FORMATS:
                    return Document.mime_type == ALLOWED_FILE_FORMATS[fmt_clean]
                return or_(
                    Document.mime_type.like(like_val, escape="\\"),
                    Document.filename.like(f"%.{escape_like(fmt_clean)}", escape="\\"),
                )
            return literal(True)

        if token.kind == "field_name":
            return exists().where(
                and_(
                    DocumentExtraction.document_id == Document.id,
                    ExtractedField.extraction_id == DocumentExtraction.id,
                    ExtractedField.is_sensitive.is_(False),
                    ExtractedField.field_name.like(like_val, escape="\\"),
                )
            )

        if token.kind == "field_value":
            # Targeted field:value query (non-sensitive fields only, including structured JSON)
            field_like = f"%{escape_like(token.value)}%"
            idx_pair_like = f"%{escape_like(token.key)}: {escape_like(token.value)}%"
            return or_(
                exists().where(
                    and_(
                        DocumentExtraction.document_id == Document.id,
                        ExtractedField.extraction_id == DocumentExtraction.id,
                        ExtractedField.is_sensitive.is_(False),
                        ExtractedField.field_name == token.key,
                        or_(
                            ExtractedField.field_value.like(field_like, escape="\\"),
                            func.cast(ExtractedField.structured_value, DocumentSearchIndex.fields_text.type).like(
                                field_like, escape="\\"
                            ),
                        ),
                    )
                ),
                and_(
                    DocumentSearchIndex.fields_text.like(f"%{escape_like(token.key)}:%", escape="\\"),
                    DocumentSearchIndex.fields_text.like(field_like, escape="\\"),
                ),
                DocumentSearchIndex.fields_text.like(idx_pair_like, escape="\\"),
            )

        # Free-text token across requested search_scope
        filename_clause = or_(
            Document.filename.like(like_val, escape="\\"),
            Document.display_name.like(like_val, escape="\\"),
        )
        metadata_clause = or_(
            filename_clause,
            Document.document_type.like(like_val, escape="\\"),
            Document.status.like(like_val, escape="\\"),
            DocumentWorkflow.assigned_queue.like(like_val, escape="\\"),
            DocumentSearchIndex.metadata_text.like(like_val, escape="\\"),
        )

        # Check MySQL FULLTEXT eligibility for sanitized text & fields
        ft_token = _can_use_fulltext_token(token.value)
        if ft_token is not None:
            sanitized_text_clause = or_(
                text("MATCH(document_search_indexes.sanitized_text) AGAINST(:ft_tok IN BOOLEAN MODE)").bindparams(
                    ft_tok=ft_token
                ),
                DocumentSearchIndex.sanitized_text.like(like_val, escape="\\"),
            )
            fields_text_idx_clause = or_(
                text("MATCH(document_search_indexes.fields_text) AGAINST(:ft_f_tok IN BOOLEAN MODE)").bindparams(
                    ft_f_tok=ft_token
                ),
                DocumentSearchIndex.fields_text.like(like_val, escape="\\"),
            )
        else:
            sanitized_text_clause = DocumentSearchIndex.sanitized_text.like(like_val, escape="\\")
            fields_text_idx_clause = DocumentSearchIndex.fields_text.like(like_val, escape="\\")

        fields_clause = or_(
            fields_text_idx_clause,
            exists().where(
                and_(
                    DocumentExtraction.document_id == Document.id,
                    ExtractedField.extraction_id == DocumentExtraction.id,
                    ExtractedField.is_sensitive.is_(False),
                    or_(
                        ExtractedField.field_name.like(like_val, escape="\\"),
                        ExtractedField.field_value.like(like_val, escape="\\"),
                    ),
                )
            ),
        )

        if search_scope == "filename":
            return filename_clause
        if search_scope == "text":
            return sanitized_text_clause
        if search_scope == "fields":
            return fields_clause
        # Default "all"
        return or_(metadata_clause, fields_clause, sanitized_text_clause)

    def _compute_match_evidence(
        self,
        db: Session,
        document: Document,
        parsed_query: ParsedSearchQuery,
        search_scope: str,
        relevance_score: Optional[float],
        *,
        idx_row: Optional[DocumentSearchIndex] = None,
        non_sensitive_fields: Optional[List[ExtractedField]] = None,
    ) -> Optional[SearchMatchMetadata]:
        """Builds privacy-safe contextual match metadata for a matching document."""
        if parsed_query.is_empty:
            return None

        terms = parsed_query.highlight_terms or [t.value for t in parsed_query.tokens]
        terms = [t for t in terms if t]
        if not terms:
            return None

        if idx_row is None:
            idx_row = document.search_index
        effective_name = document.display_name or document.filename

        def _extract_excerpt(text_val: str, term: str, window: int = 150) -> Optional[str]:
            if not text_val or not term:
                return None
            pos = text_val.lower().find(term.lower())
            if pos == -1:
                return None
            start = max(0, pos - 45)
            end = min(len(text_val), pos + len(term) + 95)
            excerpt = re.sub(r"\s+", " ", text_val[start:end]).strip()
            if start > 0:
                excerpt = "..." + excerpt
            if end < len(text_val):
                excerpt = excerpt + "..."
            return excerpt[:window]

        # 1. Filename / display name match
        if search_scope in {"all", "filename"}:
            for t in terms:
                if t.lower() in (effective_name or "").lower() or t.lower() in (document.filename or "").lower():
                    return SearchMatchMetadata(
                        matched_source="filename",
                        matched_field_name=None,
                        snippet=effective_name,
                        matched_terms=terms,
                        relevance_score=relevance_score,
                        source_page=None,
                    )

        # 2. Structured field match (non-sensitive only!)
        if search_scope in {"all", "fields"}:
            fields: List[ExtractedField] = []
            if non_sensitive_fields is not None:
                fields = non_sensitive_fields
            else:
                ext_row = (
                    db.query(DocumentExtraction)
                    .filter(DocumentExtraction.document_id == document.id)
                    .order_by(DocumentExtraction.id.desc())
                    .first()
                )
                if ext_row is not None:
                    fields = (
                        db.query(ExtractedField)
                        .filter(
                            ExtractedField.extraction_id == ext_row.id,
                            ExtractedField.is_sensitive.is_(False),
                        )
                        .order_by(ExtractedField.id.asc())
                        .all()
                    )
            if fields:
                for f in fields:
                    fname_lower = (f.field_name or "").strip().lower()
                    if fname_lower in SENSITIVE_FIELD_NAMES or (
                        (document.document_type or "").strip().lower() == "identity_document"
                        and fname_lower == "document_number"
                    ):
                        continue
                    combined = " ".join(
                        p
                        for p in (
                            f.field_name,
                            f.field_value or "",
                            _flatten_structured_value(f.structured_value),
                        )
                        if p
                    )
                    for t in terms:
                        if t.lower() in combined.lower():
                            snippet_val = f.field_value or _flatten_structured_value(f.structured_value) or f.field_name
                            if len(snippet_val) > 150:
                                snippet_val = _extract_excerpt(snippet_val, t) or snippet_val[:147] + "..."
                            return SearchMatchMetadata(
                                matched_source="structured_field",
                                matched_field_name=f.field_name,
                                snippet=f"{f.field_name}: {snippet_val}",
                                matched_terms=terms,
                                relevance_score=relevance_score,
                                source_page=f.source_page,
                            )

        # 3. Extracted sanitized text match
        if search_scope in {"all", "text"} and idx_row and idx_row.sanitized_text:
            sanitized = idx_row.sanitized_text
            for t in terms:
                pos = sanitized.lower().find(t.lower())
                if pos != -1:
                    page_num = locate_source_page(sanitized, pos)
                    excerpt = _extract_excerpt(sanitized, t)
                    return SearchMatchMetadata(
                        matched_source="extracted_text",
                        matched_field_name=None,
                        snippet=excerpt,
                        matched_terms=terms,
                        relevance_score=relevance_score,
                        source_page=page_num,
                    )

        # 4. Metadata fallback
        if idx_row and idx_row.metadata_text:
            for t in terms:
                if t.lower() in idx_row.metadata_text.lower():
                    return SearchMatchMetadata(
                        matched_source="metadata",
                        matched_field_name=None,
                        snippet=_extract_excerpt(idx_row.metadata_text, t) or idx_row.metadata_text[:150],
                        matched_terms=terms,
                        relevance_score=relevance_score,
                        source_page=None,
                    )

        return SearchMatchMetadata(
            matched_source="metadata",
            matched_field_name=None,
            snippet=effective_name,
            matched_terms=terms,
            relevance_score=relevance_score,
            source_page=None,
        )

    def search_documents(
        self,
        db: Session,
        user_id: int,
        *,
        search: Optional[str] = None,
        search_scope: str = "all",
        document_type: Optional[str] = None,
        status: Optional[str] = None,
        file_format: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        updated_from: Optional[str] = None,
        updated_to: Optional[str] = None,
        size_min: Optional[int] = None,
        size_max: Optional[int] = None,
        confidence_min: Optional[float] = None,
        confidence_max: Optional[float] = None,
        needs_review: Optional[bool] = None,
        classification_reviewed: Optional[bool] = None,
        unclassified: Optional[bool] = None,
        extraction_method: Optional[str] = None,
        has_extraction: Optional[bool] = None,
        has_fields_needing_review: Optional[bool] = None,
        has_edited_fields: Optional[bool] = None,
        has_approved_fields: Optional[bool] = None,
        workflow_status: Optional[str] = None,
        assigned_queue: Optional[str] = None,
        review_required_after_reprocess: Optional[bool] = None,
        job_status: Optional[str] = None,
        has_active_job: Optional[bool] = None,
        archived: str = "active",
        sort_by: Optional[str] = None,
        sort_order: str = "desc",
        skip: int = 0,
        limit: int = 50,
    ) -> Dict[str, Any]:
        """
        Executes validated, tenant-isolated server-side search, composable filtering,
        deterministic sorting, duplicate-free pagination, and batch page enrichment.
        """
        # 1. Validate query controls
        norm_scope = (search_scope or "all").strip().lower()
        if norm_scope not in ALLOWED_SEARCH_SCOPES:
            raise ValidationException(
                message=f"Unsupported search_scope '{search_scope}'.",
                details={"allowed_scopes": sorted(ALLOWED_SEARCH_SCOPES)},
            )

        norm_archived = (archived or "active").strip().lower()
        if norm_archived not in ALLOWED_ARCHIVE_FILTERS:
            raise ValidationException(
                message=f"Unsupported archived filter '{archived}'.",
                details={"allowed_values": sorted(ALLOWED_ARCHIVE_FILTERS)},
            )

        norm_sort_order = (sort_order or "desc").strip().lower()
        if norm_sort_order not in ALLOWED_SORT_ORDERS:
            raise ValidationException(
                message=f"Unsupported sort_order '{sort_order}'.",
                details={"allowed_orders": sorted(ALLOWED_SORT_ORDERS)},
            )

        parsed_query = parse_search_query(search)
        default_sort = "relevance" if not parsed_query.is_empty else "created_at"
        norm_sort_by = (sort_by or default_sort).strip().lower()
        if norm_sort_by not in ALLOWED_SORT_FIELDS:
            raise ValidationException(
                message=f"Unsupported sort_by field '{sort_by}'.",
                details={"allowed_sort_fields": sorted(ALLOWED_SORT_FIELDS)},
            )
        if norm_sort_by == "relevance" and parsed_query.is_empty:
            norm_sort_by = "created_at"

        if skip < 0:
            raise ValidationException(message="skip must be >= 0.")
        if limit < 1 or limit > MAX_PAGE_LIMIT:
            raise ValidationException(
                message=f"limit must be between 1 and {MAX_PAGE_LIMIT}.",
                details={"max_limit": MAX_PAGE_LIMIT},
            )

        if size_min is not None and size_min < 0:
            raise ValidationException(message="size_min cannot be negative.")
        if size_max is not None and size_max < 0:
            raise ValidationException(message="size_max cannot be negative.")
        if size_min is not None and size_max is not None and size_min > size_max:
            raise ValidationException(message="size_min cannot exceed size_max.")

        if confidence_min is not None and not (0.0 <= confidence_min <= 1.0):
            raise ValidationException(message="confidence_min must be between 0.0 and 1.0.")
        if confidence_max is not None and not (0.0 <= confidence_max <= 1.0):
            raise ValidationException(message="confidence_max must be between 0.0 and 1.0.")
        if confidence_min is not None and confidence_max is not None and confidence_min > confidence_max:
            raise ValidationException(message="confidence_min cannot exceed confidence_max.")

        if job_status is not None and job_status not in SUPPORTED_JOB_STATUSES:
            raise ValidationException(
                message=f"Unsupported job_status filter '{job_status}'.",
                details={"allowed_statuses": SUPPORTED_JOB_STATUSES},
            )

        if file_format is not None:
            fmt = file_format.strip().lower().lstrip(".")
            if fmt not in ALLOWED_FILE_FORMATS:
                raise ValidationException(
                    message=f"Unsupported file_format '{file_format}'.",
                    details={"allowed_formats": sorted(ALLOWED_FILE_FORMATS.keys())},
                )
        else:
            fmt = None

        # Sync derived search index lazily for owned documents when searching
        if not parsed_query.is_empty:
            self.ensure_user_indexes_synced(db, user_id)

        # Latest job subquery (at most 1 row per document -> guarantees no duplicate document rows!)
        latest_job_ids_subq = (
            db.query(
                ProcessingJob.document_id.label("doc_id"),
                func.max(ProcessingJob.id).label("max_job_id"),
            )
            .filter(ProcessingJob.user_id == user_id)
            .group_by(ProcessingJob.document_id)
            .subquery()
        )
        latest_job_alias = (
            db.query(ProcessingJob)
            .join(latest_job_ids_subq, ProcessingJob.id == latest_job_ids_subq.c.max_job_id)
            .subquery()
        )

        # Base query joined strictly with 1:1 / max-1 tables
        query = (
            db.query(Document)
            .outerjoin(DocumentClassification, DocumentClassification.document_id == Document.id)
            .outerjoin(DocumentWorkflow, DocumentWorkflow.document_id == Document.id)
            .outerjoin(DocumentSearchIndex, DocumentSearchIndex.document_id == Document.id)
            .outerjoin(latest_job_alias, latest_job_alias.c.document_id == Document.id)
            .filter(Document.user_id == user_id)
        )

        # Archive filter
        if norm_archived == "active":
            query = query.filter(Document.is_archived.is_(False))
        elif norm_archived == "archived":
            query = query.filter(Document.is_archived.is_(True))

        # Document metadata filters
        if document_type:
            query = query.filter(Document.document_type == document_type.strip().lower())
        if status:
            query = query.filter(Document.status == status.strip().lower())
        if fmt is not None:
            query = query.filter(Document.mime_type == ALLOWED_FILE_FORMATS[fmt])
        if date_from:
            query = query.filter(Document.created_at >= _parse_iso_datetime(date_from, is_end=False))
        if date_to:
            query = query.filter(Document.created_at <= _parse_iso_datetime(date_to, is_end=True))
        if updated_from:
            query = query.filter(Document.updated_at >= _parse_iso_datetime(updated_from, is_end=False))
        if updated_to:
            query = query.filter(Document.updated_at <= _parse_iso_datetime(updated_to, is_end=True))
        if size_min is not None:
            query = query.filter(Document.file_size >= size_min)
        if size_max is not None:
            query = query.filter(Document.file_size <= size_max)

        # Classification filters (handling missing classification records explicitly)
        if confidence_min is not None:
            query = query.filter(
                Document.classification_confidence.isnot(None),
                Document.classification_confidence >= confidence_min,
            )
        if confidence_max is not None:
            query = query.filter(
                Document.classification_confidence.isnot(None),
                Document.classification_confidence <= confidence_max,
            )
        if needs_review is not None:
            if needs_review:
                query = query.filter(DocumentClassification.needs_review.is_(True))
            else:
                query = query.filter(
                    or_(
                        DocumentClassification.id.is_(None),
                        DocumentClassification.needs_review.is_(False),
                    )
                )
        if classification_reviewed is not None:
            if classification_reviewed:
                query = query.filter(DocumentClassification.is_manually_reviewed.is_(True))
            else:
                query = query.filter(
                    or_(
                        DocumentClassification.id.is_(None),
                        DocumentClassification.is_manually_reviewed.is_(False),
                    )
                )
        if unclassified is not None:
            if unclassified:
                query = query.filter(
                    or_(
                        DocumentClassification.id.is_(None),
                        Document.document_type == "unknown",
                    )
                )
            else:
                query = query.filter(
                    DocumentClassification.id.isnot(None),
                    Document.document_type != "unknown",
                )

        # Extraction filters (via EXISTS so document rows are never duplicated)
        if has_extraction is not None:
            ext_exists = exists().where(
                and_(
                    DocumentExtraction.document_id == Document.id,
                    DocumentExtraction.raw_text.isnot(None),
                    DocumentExtraction.raw_text != "",
                )
            )
            query = query.filter(ext_exists if has_extraction else ~ext_exists)

        if extraction_method:
            norm_ext_method = extraction_method.strip().lower()
            if norm_ext_method in {"rule_based", "ai", "hybrid"}:
                method_exists = or_(
                    latest_job_alias.c.executed_extraction_mode == norm_ext_method,
                    exists().where(
                        and_(
                            DocumentExtraction.document_id == Document.id,
                            ExtractedField.extraction_id == DocumentExtraction.id,
                            or_(
                                ExtractedField.extraction_method == norm_ext_method,
                                ExtractedField.extraction_method.like(f"{escape_like(norm_ext_method)}%", escape="\\"),
                            ),
                        )
                    ),
                )
            else:
                method_exists = or_(
                    exists().where(
                        and_(
                            DocumentExtraction.document_id == Document.id,
                            DocumentExtraction.extraction_method == norm_ext_method,
                        )
                    ),
                    exists().where(
                        and_(
                            DocumentExtraction.document_id == Document.id,
                            ExtractedField.extraction_id == DocumentExtraction.id,
                            ExtractedField.extraction_method == norm_ext_method,
                        )
                    ),
                )
            query = query.filter(method_exists)

        threshold = float(settings.DEFAULT_CONFIDENCE_THRESHOLD)
        if has_fields_needing_review is not None:
            needs_f_exists = exists().where(
                and_(
                    DocumentExtraction.document_id == Document.id,
                    ExtractedField.extraction_id == DocumentExtraction.id,
                    or_(
                        ExtractedField.is_validated.is_(False),
                        and_(
                            ExtractedField.confidence_score.isnot(None),
                            ExtractedField.confidence_score < threshold,
                        ),
                    ),
                )
            )
            query = query.filter(needs_f_exists if has_fields_needing_review else ~needs_f_exists)

        if has_edited_fields is not None:
            edited_exists = exists().where(
                and_(
                    DocumentExtraction.document_id == Document.id,
                    ExtractedField.extraction_id == DocumentExtraction.id,
                    ExtractedField.is_edited.is_(True),
                )
            )
            query = query.filter(edited_exists if has_edited_fields else ~edited_exists)

        if has_approved_fields is not None:
            approved_exists = exists().where(
                and_(
                    DocumentExtraction.document_id == Document.id,
                    ExtractedField.extraction_id == DocumentExtraction.id,
                    ExtractedField.is_validated.is_(True),
                )
            )
            query = query.filter(approved_exists if has_approved_fields else ~approved_exists)

        # Workflow filters
        if workflow_status:
            query = query.filter(DocumentWorkflow.workflow_status == workflow_status.strip().lower())
        if assigned_queue:
            query = query.filter(DocumentWorkflow.assigned_queue == assigned_queue.strip())
        if review_required_after_reprocess is not None:
            json_flag = func.json_extract(DocumentWorkflow.workflow_metadata, "$.review_required_after_reprocess")
            if review_required_after_reprocess:
                query = query.filter(DocumentWorkflow.id.isnot(None), json_flag == True)  # noqa: E712
            else:
                query = query.filter(
                    or_(
                        DocumentWorkflow.id.is_(None),
                        json_flag.is_(None),
                        json_flag != True,  # noqa: E712
                    )
                )

        # Latest Processing Job filters (never matches unrelated historical jobs)
        if job_status is not None:
            query = query.filter(latest_job_alias.c.status == job_status)
        if has_active_job is not None:
            if has_active_job:
                query = query.filter(latest_job_alias.c.status.in_(ACTIVE_JOB_STATUSES))
            else:
                query = query.filter(
                    or_(
                        latest_job_alias.c.id.is_(None),
                        ~latest_job_alias.c.status.in_(ACTIVE_JOB_STATUSES),
                    )
                )

        # Apply search predicates (AND across parsed tokens)
        if not parsed_query.is_empty:
            for tok in parsed_query.tokens:
                query = query.filter(self._build_token_predicate(tok, norm_scope, None))

        # Compute relevance score expression when searching
        relevance_expr = literal(0.0)
        if not parsed_query.is_empty:
            terms_for_score = parsed_query.highlight_terms or [t.value for t in parsed_query.tokens]
            primary_term = terms_for_score[0] if terms_for_score else ""
            primary_like = f"%{escape_like(primary_term)}%"
            eff_name_col = func.coalesce(Document.display_name, Document.filename)

            relevance_expr = (
                case((func.lower(eff_name_col) == primary_term.lower(), 100.0), else_=0.0)
                + case((eff_name_col.like(primary_like, escape="\\"), 60.0), else_=0.0)
                + case((DocumentSearchIndex.fields_text.like(primary_like, escape="\\"), 40.0), else_=0.0)
                + case((DocumentSearchIndex.metadata_text.like(primary_like, escape="\\"), 25.0), else_=0.0)
                + case((DocumentSearchIndex.sanitized_text.like(primary_like, escape="\\"), 20.0), else_=0.0)
            )
            ft_primary = _can_use_fulltext_token(primary_term)
            if ft_primary is not None:
                relevance_expr = relevance_expr + case(
                    (
                        text("MATCH(document_search_indexes.sanitized_text) AGAINST(:ft_rel IN BOOLEAN MODE)").bindparams(
                            ft_rel=ft_primary
                        ),
                        15.0,
                    ),
                    else_=0.0,
                )

        # Deterministic sort mapping + NULLS LAST semantics + deterministic ID tie-breaker
        is_asc = norm_sort_order == "asc"
        eff_name_expr = func.coalesce(Document.display_name, Document.filename)
        id_tie_breaker = Document.id.asc() if is_asc else Document.id.desc()

        def _null_safe_order(col: Any) -> List[Any]:
            null_flag = case((col.is_(None), 1), else_=0).asc()
            return [null_flag, col.asc() if is_asc else col.desc(), id_tie_breaker]

        if norm_sort_by == "relevance":
            order_clauses = [
                relevance_expr.asc() if is_asc else relevance_expr.desc(),
                Document.updated_at.desc(),
                Document.id.desc(),
            ]
        elif norm_sort_by == "filename":
            order_clauses = [eff_name_expr.asc() if is_asc else eff_name_expr.desc(), id_tie_breaker]
        elif norm_sort_by == "file_size":
            order_clauses = [Document.file_size.asc() if is_asc else Document.file_size.desc(), id_tie_breaker]
        elif norm_sort_by == "document_type":
            order_clauses = [Document.document_type.asc() if is_asc else Document.document_type.desc(), id_tie_breaker]
        elif norm_sort_by == "status":
            order_clauses = [Document.status.asc() if is_asc else Document.status.desc(), id_tie_breaker]
        elif norm_sort_by == "updated_at":
            order_clauses = [Document.updated_at.asc() if is_asc else Document.updated_at.desc(), id_tie_breaker]
        elif norm_sort_by == "classification_confidence":
            order_clauses = _null_safe_order(Document.classification_confidence)
        elif norm_sort_by == "workflow_status":
            order_clauses = _null_safe_order(DocumentWorkflow.workflow_status)
        else:  # created_at
            order_clauses = [Document.created_at.asc() if is_asc else Document.created_at.desc(), id_tie_breaker]

        total = int(query.count() or 0)
        if not parsed_query.is_empty:
            rows = (
                query.add_columns(relevance_expr.label("relevance_score"))
                .order_by(*order_clauses)
                .offset(skip)
                .limit(limit)
                .all()
            )
            documents = [r[0] for r in rows]
            scores_by_id = {r[0].id: float(r[1] or 0.0) for r in rows}
        else:
            documents = query.order_by(*order_clauses).offset(skip).limit(limit).all()
            scores_by_id = {}

        # Batch enrich returned page ONLY (prevents N+1 queries on paginated slice)
        page_doc_ids = [d.id for d in documents]
        latest_jobs: Dict[int, ProcessingJob] = {}
        ext_methods: Dict[int, str] = {}
        field_stats: Dict[int, Tuple[int, int, bool]] = {}

        if page_doc_ids:
            max_job_rows = (
                db.query(ProcessingJob.document_id, func.max(ProcessingJob.id))
                .filter(ProcessingJob.document_id.in_(page_doc_ids))
                .group_by(ProcessingJob.document_id)
                .all()
            )
            max_job_ids = [r[1] for r in max_job_rows if r[1] is not None]
            if max_job_ids:
                for j in db.query(ProcessingJob).filter(ProcessingJob.id.in_(max_job_ids)).all():
                    latest_jobs[j.document_id] = j

            ext_rows = (
                db.query(DocumentExtraction.document_id, DocumentExtraction.extraction_method)
                .filter(DocumentExtraction.document_id.in_(page_doc_ids))
                .order_by(DocumentExtraction.id.asc())
                .all()
            )
            for doc_id, m in ext_rows:
                ext_methods[doc_id] = m

            f_rows = (
                db.query(
                    DocumentExtraction.document_id,
                    func.count(ExtractedField.id),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    or_(
                                        ExtractedField.is_validated.is_(False),
                                        and_(
                                            ExtractedField.confidence_score.isnot(None),
                                            ExtractedField.confidence_score < threshold,
                                        ),
                                    ),
                                    1,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ),
                    func.coalesce(func.sum(case((ExtractedField.is_edited.is_(True), 1), else_=0)), 0),
                )
                .join(ExtractedField, ExtractedField.extraction_id == DocumentExtraction.id)
                .filter(DocumentExtraction.document_id.in_(page_doc_ids))
                .group_by(DocumentExtraction.document_id)
                .all()
            )
            for doc_id, total_f, rev_f, edit_f in f_rows:
                field_stats[doc_id] = (int(total_f or 0), int(rev_f or 0), bool(edit_f and int(edit_f) > 0))

        search_matches: Dict[int, Optional[SearchMatchMetadata]] = {}
        if not parsed_query.is_empty and page_doc_ids:
            # Batch-load search indexes & latest non-sensitive fields for the page to eliminate N+1 queries
            page_indexes = {
                idx.document_id: idx
                for idx in db.query(DocumentSearchIndex)
                .filter(DocumentSearchIndex.document_id.in_(page_doc_ids))
                .all()
            }
            page_fields_by_doc: Dict[int, List[ExtractedField]] = {did: [] for did in page_doc_ids}
            if norm_scope in {"all", "fields"}:
                latest_ext_rows = (
                    db.query(DocumentExtraction.document_id, func.max(DocumentExtraction.id))
                    .filter(DocumentExtraction.document_id.in_(page_doc_ids))
                    .group_by(DocumentExtraction.document_id)
                    .all()
                )
                ext_to_doc = {ext_id: doc_id for doc_id, ext_id in latest_ext_rows if ext_id is not None}
                if ext_to_doc:
                    ef_rows = (
                        db.query(ExtractedField)
                        .filter(
                            ExtractedField.extraction_id.in_(list(ext_to_doc.keys())),
                            ExtractedField.is_sensitive.is_(False),
                        )
                        .order_by(ExtractedField.id.asc())
                        .all()
                    )
                    for ef in ef_rows:
                        d_id = ext_to_doc.get(ef.extraction_id)
                        if d_id is not None:
                            page_fields_by_doc[d_id].append(ef)

            for d in documents:
                search_matches[d.id] = self._compute_match_evidence(
                    db,
                    d,
                    parsed_query,
                    norm_scope,
                    scores_by_id.get(d.id),
                    idx_row=page_indexes.get(d.id),
                    non_sensitive_fields=page_fields_by_doc.get(d.id, []),
                )

        return {
            "total": total,
            "skip": skip,
            "limit": limit,
            "has_more": (skip + len(documents)) < total,
            "documents": documents,
            "latest_jobs": latest_jobs,
            "ext_methods": ext_methods,
            "field_stats": field_stats,
            "search_matches": search_matches,
        }


document_search_service = DocumentSearchService()
