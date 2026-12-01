"""
Layout-Aware Document Processor (Phase 13.4).

Extracts normalized structural layout representations (`LayoutDocument`, `LayoutPage`,
`LayoutBlock`, `LayoutLine`, `LayoutWord`) plus basic column and table-row analysis from
digital PDFs (via PyMuPDF) and raster images / scanned PDFs (via Tesseract OCR).

Coordinate Convention
---------------------
All bounding boxes (`BoundingBox`) use a normalized top-left origin coordinate space:
- `(x0, y0)` is the top-left corner; `(x1, y1)` is the bottom-right corner.
- `x0, x1` are normalized by page width into `[0.0, 1.0]` (left=0.0, right=1.0).
- `y0, y1` are normalized by page height into `[0.0, 1.0]` (top=0.0, bottom=1.0).
- Absolute page `width` and `height` (PDF points or image pixels) are retained on `LayoutPage`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import fitz  # PyMuPDF
from PIL import Image, ImageOps, UnidentifiedImageError
import pytesseract

from app.core.config import get_settings
from app.processors.ocr_extractor import ocr_extractor
from app.processors.pdf_extractor import pdf_extractor

logger = logging.getLogger("idp.processors.layout")
settings = get_settings()

SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
SUPPORTED_IMAGE_FORMATS = {"PNG", "JPEG", "JPG"}
SUPPORTED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
SUPPORTED_MIME_TYPES = {"application/pdf", "image/png", "image/jpeg", "image/jpg"}


class LayoutExtractionError(Exception):
    """Predictable domain error raised on unreadable, missing, or unsupported inputs."""

    def __init__(self, message: str, *, error_code: str = "LAYOUT_EXTRACTION_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code


def _clamp01(val: float) -> float:
    return round(min(max(float(val), 0.0), 1.0), 4)


@dataclass(frozen=True)
class BoundingBox:
    """
    Normalized bounding box with top-left origin in `[0.0, 1.0]`.
    `x0 <= x1` horizontally (left -> right) and `y0 <= y1` vertically (top -> bottom).
    """
    x0: float
    y0: float
    x1: float
    y1: float

    @classmethod
    def from_raw(
        cls,
        raw_x0: float,
        raw_y0: float,
        raw_x1: float,
        raw_y1: float,
        page_width: float,
        page_height: float,
    ) -> "BoundingBox":
        w = max(float(page_width), 1.0)
        h = max(float(page_height), 1.0)
        nx0 = _clamp01(min(raw_x0, raw_x1) / w)
        ny0 = _clamp01(min(raw_y0, raw_y1) / h)
        nx1 = _clamp01(max(raw_x0, raw_x1) / w)
        ny1 = _clamp01(max(raw_y0, raw_y1) / h)
        return cls(x0=nx0, y0=ny0, x1=nx1, y1=ny1)

    @classmethod
    def merge(cls, boxes: Sequence["BoundingBox"]) -> "BoundingBox":
        if not boxes:
            return cls(0.0, 0.0, 0.0, 0.0)
        return cls(
            x0=min(b.x0 for b in boxes),
            y0=min(b.y0 for b in boxes),
            x1=max(b.x1 for b in boxes),
            y1=max(b.y1 for b in boxes),
        )

    @property
    def width(self) -> float:
        return round(max(0.0, self.x1 - self.x0), 4)

    @property
    def height(self) -> float:
        return round(max(0.0, self.y1 - self.y0), 4)

    @property
    def center_x(self) -> float:
        return round((self.x0 + self.x1) / 2.0, 4)

    @property
    def center_y(self) -> float:
        return round((self.y0 + self.y1) / 2.0, 4)

    def to_list(self) -> List[float]:
        return [self.x0, self.y0, self.x1, self.y1]

    def to_dict(self) -> Dict[str, float]:
        return {"x0": self.x0, "y0": self.y0, "x1": self.x1, "y1": self.y1}


@dataclass
class LayoutWord:
    """Single word token with normalized bounding box, reading order, and optional confidence."""
    text: str
    bbox: BoundingBox
    reading_order: int = 0
    confidence: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "bbox": self.bbox.to_dict(),
            "reading_order": self.reading_order,
            "confidence": self.confidence,
        }


@dataclass
class LayoutLine:
    """Visual text line grouping ordered words."""
    text: str
    bbox: BoundingBox
    reading_order: int = 0
    words: List[LayoutWord] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "bbox": self.bbox.to_dict(),
            "reading_order": self.reading_order,
            "words": [w.to_dict() for w in self.words],
        }


@dataclass
class LayoutBlock:
    """Page content block with lines, bounding box, block type, and reading order."""
    block_id: str
    page_number: int
    text: str
    bbox: BoundingBox
    block_type: str = "text"
    reading_order: int = 0
    lines: List[LayoutLine] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "block_id": self.block_id,
            "page_number": self.page_number,
            "text": self.text,
            "bbox": self.bbox.to_dict(),
            "block_type": self.block_type,
            "reading_order": self.reading_order,
            "lines": [line.to_dict() for line in self.lines],
        }


@dataclass
class LayoutTableCell:
    """Individual cell inside a conservatively detected table row."""
    text: str
    bbox: BoundingBox
    row_index: int
    col_index: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "bbox": self.bbox.to_dict(),
            "row_index": self.row_index,
            "col_index": self.col_index,
        }


@dataclass
class LayoutTableRow:
    """Horizontal row belonging to a detected table structure."""
    row_index: int
    bbox: BoundingBox
    cells: List[LayoutTableCell] = field(default_factory=list)
    text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "row_index": self.row_index,
            "bbox": self.bbox.to_dict(),
            "text": self.text,
            "cells": [c.to_dict() for c in self.cells],
        }


@dataclass
class LayoutTable:
    """Conservatively detected table-like region on a page."""
    table_id: str
    page_number: int
    bbox: BoundingBox
    rows: List[LayoutTableRow] = field(default_factory=list)
    column_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "table_id": self.table_id,
            "page_number": self.page_number,
            "bbox": self.bbox.to_dict(),
            "column_count": self.column_count,
            "rows": [r.to_dict() for r in self.rows],
        }


@dataclass
class LayoutColumn:
    """Approximate vertical column band detected on a page."""
    column_index: int
    x0: float
    x1: float
    block_ids: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "column_index": self.column_index,
            "x0": self.x0,
            "x1": self.x1,
            "block_ids": list(self.block_ids),
        }


@dataclass
class LayoutPage:
    """Normalized single-page layout container preserving dimensions, blocks, and reading order."""
    page_number: int
    width: float
    height: float
    blocks: List[LayoutBlock] = field(default_factory=list)
    reading_order: List[str] = field(default_factory=list)
    columns: List[LayoutColumn] = field(default_factory=list)
    tables: List[LayoutTable] = field(default_factory=list)

    @property
    def lines(self) -> List[LayoutLine]:
        return [line for block in self.blocks for line in block.lines]

    @property
    def words(self) -> List[LayoutWord]:
        return [word for block in self.blocks for line in block.lines for word in line.words]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "page_number": self.page_number,
            "width": self.width,
            "height": self.height,
            "reading_order": list(self.reading_order),
            "blocks": [b.to_dict() for b in self.blocks],
            "columns": [c.to_dict() for c in self.columns],
            "tables": [t.to_dict() for t in self.tables],
        }


@dataclass
class LayoutDocument:
    """Top-level normalized layout structure across PDF and OCR sources."""
    total_pages: int
    pages: List[LayoutPage] = field(default_factory=list)
    extraction_method: str = "unknown"
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_pages": self.total_pages,
            "extraction_method": self.extraction_method,
            "metadata": dict(self.metadata),
            "pages": [p.to_dict() for p in self.pages],
        }

    def to_context_dict(self) -> Dict[str, Any]:
        """Compact summary representation suitable for downstream AI layout context."""
        return {
            "total_pages": self.total_pages,
            "extraction_method": self.extraction_method,
            "coordinate_convention": "normalized_top_left_0_to_1",
            "pages": [
                {
                    "page_number": p.page_number,
                    "width": p.width,
                    "height": p.height,
                    "column_count": len(p.columns),
                    "table_count": len(p.tables),
                    "block_count": len(p.blocks),
                    "reading_order": list(p.reading_order),
                }
                for p in self.pages
            ],
        }


class LayoutExtractor:
    """
    Reusable layout extraction service supporting digital PDFs (PyMuPDF) and
    raster images / scanned PDFs (Tesseract OCR via pytesseract.image_to_data).
    """

    # Column and table detection tuning constants (normalized [0, 1] scale)
    COLUMN_MERGE_OVERLAP = 0.03
    FULL_WIDTH_BLOCK_RATIO = 0.65
    ROW_Y_TOLERANCE = 0.014
    CELL_GAP_THRESHOLD = 0.035
    COLUMN_ANCHOR_TOLERANCE = 0.06
    MAX_TABLE_ROW_VERTICAL_GAP = 0.09

    # -------------------------------------------------------------------------
    # Basic Layout Analysis Helpers
    # -------------------------------------------------------------------------

    def detect_columns(self, blocks: Sequence[LayoutBlock]) -> List[LayoutColumn]:
        """
        Deterministically groups narrow/medium content blocks into approximate
        vertical columns based on horizontal `[x0, x1]` overlap.
        Full-width spans (headers/footers/banners) are excluded from column splitting
        when narrower side-by-side blocks exist.
        """
        text_blocks = [b for b in blocks if b.text.strip()]
        if not text_blocks:
            return []

        narrow_blocks = [b for b in text_blocks if b.bbox.width < self.FULL_WIDTH_BLOCK_RATIO]
        candidates = narrow_blocks if len(narrow_blocks) >= 2 else text_blocks

        # Cluster x-intervals sorted by x0
        sorted_cands = sorted(candidates, key=lambda b: (b.bbox.x0, b.bbox.y0))
        clusters: List[Dict[str, Any]] = []

        for blk in sorted_cands:
            placed = False
            for col in clusters:
                overlap = min(blk.bbox.x1, col["x1"]) - max(blk.bbox.x0, col["x0"])
                if overlap > self.COLUMN_MERGE_OVERLAP or (
                    blk.bbox.x0 >= col["x0"] and blk.bbox.x1 <= col["x1"]
                ):
                    col["x0"] = min(col["x0"], blk.bbox.x0)
                    col["x1"] = max(col["x1"], blk.bbox.x1)
                    col["blocks"].append(blk)
                    placed = True
                    break
            if not placed:
                clusters.append(
                    {
                        "x0": blk.bbox.x0,
                        "x1": blk.bbox.x1,
                        "blocks": [blk],
                    }
                )

        # Merge clusters whose final intervals genuinely overlap beyond tolerance
        merged: List[Dict[str, Any]] = []
        for col in sorted(clusters, key=lambda c: c["x0"]):
            if merged:
                prev = merged[-1]
                overlap = min(col["x1"], prev["x1"]) - max(col["x0"], prev["x0"])
                if overlap > self.COLUMN_MERGE_OVERLAP:
                    prev["x0"] = min(prev["x0"], col["x0"])
                    prev["x1"] = max(prev["x1"], col["x1"])
                    prev["blocks"].extend(col["blocks"])
                    continue
            merged.append(col)

        # Attach full-width blocks to column 0 if only 1 column ended up existing
        if len(merged) == 1 and len(narrow_blocks) < len(text_blocks):
            known_ids = {b.block_id for b in merged[0]["blocks"]}
            for b in text_blocks:
                if b.block_id not in known_ids:
                    merged[0]["blocks"].append(b)
                    merged[0]["x0"] = min(merged[0]["x0"], b.bbox.x0)
                    merged[0]["x1"] = max(merged[0]["x1"], b.bbox.x1)

        columns: List[LayoutColumn] = []
        for idx, col in enumerate(merged):
            col_blocks = sorted(col["blocks"], key=lambda b: (b.bbox.y0, b.bbox.x0))
            columns.append(
                LayoutColumn(
                    column_index=idx,
                    x0=col["x0"],
                    x1=col["x1"],
                    block_ids=[b.block_id for b in col_blocks],
                )
            )
        return columns

    def order_blocks_reading_order(
        self,
        blocks: Sequence[LayoutBlock],
        columns: Optional[Sequence[LayoutColumn]] = None,
    ) -> List[LayoutBlock]:
        """
        Orders blocks in deterministic human reading order.
        When multi-column bands exist, processes top banners first, then multi-column
        regions column-by-column left-to-right (top-to-bottom within each column),
        followed by bottom banners/footers.
        """
        if not blocks:
            return []

        detected_cols = list(columns) if columns is not None else self.detect_columns(blocks)
        if len(detected_cols) <= 1:
            return sorted(
                blocks,
                key=lambda b: (round(b.bbox.y0 / 0.01), b.bbox.x0, b.bbox.y0),
            )

        col_lookup: Dict[str, int] = {}
        for col in detected_cols:
            for bid in col.block_ids:
                col_lookup[bid] = col.column_index

        col_blocks = [b for b in blocks if b.block_id in col_lookup]
        if not col_blocks:
            return sorted(blocks, key=lambda b: (round(b.bbox.y0 / 0.01), b.bbox.x0))

        min_col_y = min(b.bbox.y0 for b in col_blocks)
        max_col_y = max(b.bbox.y1 for b in col_blocks)

        top_banners: List[LayoutBlock] = []
        bottom_banners: List[LayoutBlock] = []
        middle_blocks: List[LayoutBlock] = []

        for blk in blocks:
            if blk.block_id in col_lookup:
                middle_blocks.append(blk)
            elif blk.bbox.center_y <= min_col_y + 0.02:
                top_banners.append(blk)
            elif blk.bbox.center_y >= max_col_y - 0.02:
                bottom_banners.append(blk)
            else:
                middle_blocks.append(blk)

        top_banners.sort(key=lambda b: (round(b.bbox.y0 / 0.01), b.bbox.x0))
        bottom_banners.sort(key=lambda b: (round(b.bbox.y0 / 0.01), b.bbox.x0))

        # Order column-assigned blocks column-by-column left->right, top->bottom
        ordered_middle = sorted(
            middle_blocks,
            key=lambda b: (
                col_lookup.get(b.block_id, 0),
                round(b.bbox.y0 / 0.01),
                b.bbox.y0,
                b.bbox.x0,
            ),
        )
        return top_banners + ordered_middle + bottom_banners

    def _assign_reading_order(self, page: LayoutPage) -> None:
        """Assigns monotonic reading_order indices across blocks, lines, and words on page."""
        ordered_blocks = self.order_blocks_reading_order(page.blocks, page.columns)
        page.blocks = ordered_blocks
        page.reading_order = [b.block_id for b in ordered_blocks]

        line_counter = 0
        word_counter = 0
        for blk_idx, blk in enumerate(page.blocks):
            blk.reading_order = blk_idx
            blk.lines.sort(key=lambda l: (round(l.bbox.y0 / 0.008), l.bbox.x0, l.bbox.y0))
            for line in blk.lines:
                line.reading_order = line_counter
                line_counter += 1
                line.words.sort(key=lambda w: (w.bbox.x0, w.bbox.y0))
                for word in line.words:
                    word.reading_order = word_counter
                    word_counter += 1

    def group_words_into_visual_rows(self, words: Sequence[LayoutWord]) -> List[List[LayoutWord]]:
        """Groups page words into horizontal visual rows based on vertical center alignment."""
        if not words:
            return []
        sorted_words = sorted(words, key=lambda w: (w.bbox.center_y, w.bbox.x0))
        rows: List[Tuple[float, List[LayoutWord]]] = []

        for w in sorted_words:
            placed = False
            for idx, (anchor_y, row_words) in enumerate(rows):
                if abs(w.bbox.center_y - anchor_y) <= self.ROW_Y_TOLERANCE:
                    row_words.append(w)
                    # Update running mean y
                    new_y = sum(item.bbox.center_y for item in row_words) / len(row_words)
                    rows[idx] = (new_y, row_words)
                    placed = True
                    break
            if not placed:
                rows.append((w.bbox.center_y, [w]))

        return [sorted(rw, key=lambda w: w.bbox.x0) for _, rw in rows]

    def _split_row_into_cells(self, row_words: Sequence[LayoutWord]) -> List[Tuple[str, BoundingBox]]:
        """Splits a visual row of sorted words into cell chunks using wide horizontal gaps."""
        if not row_words:
            return []
        cells: List[List[LayoutWord]] = [[row_words[0]]]
        for word in row_words[1:]:
            prev = cells[-1][-1]
            gap = word.bbox.x0 - prev.bbox.x1
            if gap >= self.CELL_GAP_THRESHOLD:
                cells.append([word])
            else:
                cells[-1].append(word)

        return [
            (
                " ".join(w.text for w in chunk).strip(),
                BoundingBox.merge([w.bbox for w in chunk]),
            )
            for chunk in cells
            if any(w.text.strip() for w in chunk)
        ]

    def detect_tables(self, blocks: Sequence[LayoutBlock], page_number: int) -> List[LayoutTable]:
        """
        Conservatively detects table-like row structures by grouping vertically aligned
        visual rows containing multiple separated horizontal cell clusters whose column
        positions recur across consecutive rows.
        Avoids treating single-column prose paragraphs as tables.
        """
        all_words = [w for blk in blocks for line in blk.lines for w in line.words if w.text.strip()]
        if not all_words:
            return []

        visual_rows = self.group_words_into_visual_rows(all_words)
        split_rows: List[Tuple[BoundingBox, List[Tuple[str, BoundingBox]]]] = []
        for rw in visual_rows:
            cells = self._split_row_into_cells(rw)
            row_bbox = BoundingBox.merge([w.bbox for w in rw])
            split_rows.append((row_bbox, cells))

        # Group consecutive multi-cell rows (>= 2 cells and close vertically)
        candidate_groups: List[List[Tuple[BoundingBox, List[Tuple[str, BoundingBox]]]]] = []
        current: List[Tuple[BoundingBox, List[Tuple[str, BoundingBox]]]] = []

        for row_bbox, cells in split_rows:
            if len(cells) >= 2:
                if current:
                    prev_bbox = current[-1][0]
                    if (row_bbox.y0 - prev_bbox.y1) <= self.MAX_TABLE_ROW_VERTICAL_GAP:
                        current.append((row_bbox, cells))
                    else:
                        if len(current) >= 2:
                            candidate_groups.append(current)
                        current = [(row_bbox, cells)]
                else:
                    current = [(row_bbox, cells)]
            else:
                if len(current) >= 2:
                    candidate_groups.append(current)
                current = []

        if len(current) >= 2:
            candidate_groups.append(current)

        tables: List[LayoutTable] = []
        for grp_idx, grp in enumerate(candidate_groups):
            # Discover consistent column anchors across rows in the candidate group
            anchors: List[float] = []
            for _, cells in grp:
                for _, cbox in cells:
                    matched_anchor = False
                    for a_idx, ax in enumerate(anchors):
                        if abs(cbox.x0 - ax) <= self.COLUMN_ANCHOR_TOLERANCE:
                            anchors[a_idx] = (ax + cbox.x0) / 2.0
                            matched_anchor = True
                            break
                    if not matched_anchor:
                        anchors.append(cbox.x0)
            anchors.sort()

            # Require at least 2 distinct recurring column anchors across the rows
            anchor_hits = [0] * len(anchors)
            for _, cells in grp:
                used_cols = set()
                for _, cbox in cells:
                    best_col = min(range(len(anchors)), key=lambda i: abs(cbox.x0 - anchors[i]))
                    used_cols.add(best_col)
                for c_idx in used_cols:
                    anchor_hits[c_idx] += 1

            recurring_cols = [anchors[i] for i, hits in enumerate(anchor_hits) if hits >= 2]
            if len(recurring_cols) < 2:
                continue

            table_rows: List[LayoutTableRow] = []
            for r_idx, (row_bbox, cells) in enumerate(grp):
                row_cells: List[LayoutTableCell] = []
                for cell_text, cbox in cells:
                    col_idx = min(range(len(recurring_cols)), key=lambda i: abs(cbox.x0 - recurring_cols[i]))
                    row_cells.append(
                        LayoutTableCell(
                            text=cell_text,
                            bbox=cbox,
                            row_index=r_idx,
                            col_index=col_idx,
                        )
                    )
                table_rows.append(
                    LayoutTableRow(
                        row_index=r_idx,
                        bbox=row_bbox,
                        cells=row_cells,
                        text=" | ".join(c.text for c in row_cells),
                    )
                )

            table_bbox = BoundingBox.merge([r.bbox for r in table_rows])
            tables.append(
                LayoutTable(
                    table_id=f"p{page_number}_t{len(tables)}",
                    page_number=page_number,
                    bbox=table_bbox,
                    rows=table_rows,
                    column_count=len(recurring_cols),
                )
            )

        return tables

    def _finalize_page(self, page: LayoutPage) -> LayoutPage:
        """Runs column detection, conservative table grouping, and reading-order assignment."""
        page.columns = self.detect_columns(page.blocks)
        page.tables = self.detect_tables(page.blocks, page.page_number)

        # Conservatively mark blocks wholly inside a detected table region as block_type='table'
        for blk in page.blocks:
            for tbl in page.tables:
                if (
                    blk.bbox.x0 >= tbl.bbox.x0 - 0.02
                    and blk.bbox.x1 <= tbl.bbox.x1 + 0.02
                    and blk.bbox.y0 >= tbl.bbox.y0 - 0.02
                    and blk.bbox.y1 <= tbl.bbox.y1 + 0.02
                ):
                    blk.block_type = "table"
                    break

        self._assign_reading_order(page)
        return page

    # -------------------------------------------------------------------------
    # PDF Layout Extraction
    # -------------------------------------------------------------------------

    def _extract_pdf_page_layout(self, page: fitz.Page, page_number: int) -> LayoutPage:
        """
        Extracts single-page PDF layout using PyMuPDF's dict, blocks, and words
        APIs while avoiding duplicated text and handling blank pages cleanly.
        """
        rect = page.rect
        page_width = float(rect.width) if rect and rect.width > 0 else 1.0
        page_height = float(rect.height) if rect and rect.height > 0 else 1.0

        dict_data = page.get_text("dict") or {}
        raw_blocks = page.get_text("blocks") or []
        raw_words = page.get_text("words") or []

        # Map words cleanly by (block_no, line_no) so each word appears once
        words_by_block_line: Dict[Tuple[int, int], List[Tuple[Any, ...]]] = {}
        for w_entry in raw_words:
            # PyMuPDF tuple: (x0, y0, x1, y1, word, block_no, line_no, word_no)
            if len(w_entry) < 8:
                continue
            b_no = int(w_entry[5])
            l_no = int(w_entry[6])
            words_by_block_line.setdefault((b_no, l_no), []).append(w_entry)

        for key in words_by_block_line:
            words_by_block_line[key].sort(key=lambda w: (int(w[7]), float(w[0])))

        # Cross-reference raw_blocks metadata by block_no
        raw_block_meta: Dict[int, Tuple[Any, ...]] = {}
        for rb in raw_blocks:
            if len(rb) >= 7:
                raw_block_meta[int(rb[5])] = rb

        layout_blocks: List[LayoutBlock] = []
        used_word_keys: set[Tuple[int, int]] = set()

        for b_idx, d_block in enumerate(dict_data.get("blocks", [])):
            # PyMuPDF block type: 0 = text, 1 = image
            if d_block.get("type", 0) != 0:
                continue

            b_no = int(d_block.get("number", b_idx))
            dict_lines = d_block.get("lines", [])
            block_lines: List[LayoutLine] = []

            for l_idx, d_line in enumerate(dict_lines):
                line_words_raw = words_by_block_line.get((b_no, l_idx), [])
                used_word_keys.add((b_no, l_idx))

                line_words: List[LayoutWord] = []
                if line_words_raw:
                    for w_tup in line_words_raw:
                        w_text = str(w_tup[4]).strip()
                        if not w_text:
                            continue
                        w_bbox = BoundingBox.from_raw(
                            float(w_tup[0]),
                            float(w_tup[1]),
                            float(w_tup[2]),
                            float(w_tup[3]),
                            page_width,
                            page_height,
                        )
                        line_words.append(LayoutWord(text=w_text, bbox=w_bbox, confidence=None))

                span_text = "".join(str(s.get("text", "")) for s in d_line.get("spans", [])).strip()
                line_text = " ".join(w.text for w in line_words).strip() if line_words else span_text
                if not line_text:
                    continue

                if d_line.get("bbox") and len(d_line["bbox"]) == 4:
                    lb = d_line["bbox"]
                    line_bbox = BoundingBox.from_raw(
                        float(lb[0]), float(lb[1]), float(lb[2]), float(lb[3]),
                        page_width, page_height,
                    )
                else:
                    line_bbox = BoundingBox.merge([w.bbox for w in line_words])

                block_lines.append(LayoutLine(text=line_text, bbox=line_bbox, words=line_words))

            # Fallback: if dict block lacked lines but raw_blocks had text
            if not block_lines and b_no in raw_block_meta:
                rb_tup = raw_block_meta[b_no]
                rb_text = str(rb_tup[4]).strip()
                if rb_text:
                    rb_bbox = BoundingBox.from_raw(
                        float(rb_tup[0]), float(rb_tup[1]), float(rb_tup[2]), float(rb_tup[3]),
                        page_width, page_height,
                    )
                    block_lines.append(LayoutLine(text=rb_text, bbox=rb_bbox, words=[]))

            if not block_lines:
                continue

            if d_block.get("bbox") and len(d_block["bbox"]) == 4:
                bb = d_block["bbox"]
                block_bbox = BoundingBox.from_raw(
                    float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3]),
                    page_width, page_height,
                )
            else:
                block_bbox = BoundingBox.merge([ln.bbox for ln in block_lines])

            block_text = "\n".join(ln.text for ln in block_lines).strip()
            layout_blocks.append(
                LayoutBlock(
                    block_id=f"p{page_number}_b{len(layout_blocks)}",
                    page_number=page_number,
                    text=block_text,
                    bbox=block_bbox,
                    block_type="text",
                    lines=block_lines,
                )
            )

        layout_page = LayoutPage(
            page_number=page_number,
            width=page_width,
            height=page_height,
            blocks=layout_blocks,
        )
        return self._finalize_page(layout_page)

    def extract_from_pdf(
        self,
        file_path: Union[str, Path],
        *,
        ocr_fallback: bool = True,
    ) -> LayoutDocument:
        """
        Extracts normalized layout from a PDF file using PyMuPDF (`dict`, `blocks`, `words`).
        Falls back cleanly to OCR layout if the PDF contains negligible native text and
        Tesseract is available; handles blank pages and malformed PDFs safely.
        """
        path = Path(file_path)
        if not path.exists() or not path.is_file():
            raise LayoutExtractionError(
                f"PDF file not found at: {path}",
                error_code="FILE_NOT_FOUND",
            )

        try:
            doc = fitz.open(str(path))
        except Exception as exc:
            logger.warning("Failed to open PDF '%s' for layout extraction: %s", path.name, exc)
            raise LayoutExtractionError(
                f"Invalid or unreadable PDF file '{path.name}': {exc}",
                error_code="INVALID_PDF",
            ) from exc

        try:
            cfg = get_settings()
            if getattr(doc, "is_encrypted", False) or getattr(doc, "needs_pass", False):
                raise LayoutExtractionError(
                    f"Encrypted or password-protected PDF '{path.name}' is not supported.",
                    error_code="INVALID_PDF",
                )

            total_pages = len(doc)
            if total_pages == 0:
                return LayoutDocument(
                    total_pages=0,
                    pages=[],
                    extraction_method="pymupdf",
                    metadata={"source_file": path.name, "warnings": ["PDF contains 0 pages."]},
                )

            if total_pages > int(cfg.MAX_PDF_PAGES):
                raise LayoutExtractionError(
                    f"PDF page count ({total_pages}) exceeds layout page limit ({cfg.MAX_PDF_PAGES}).",
                    error_code="PDF_PAGE_LIMIT_EXCEEDED",
                )

            pages: List[LayoutPage] = []
            for idx in range(total_pages):
                page = doc.load_page(idx)
                pages.append(self._extract_pdf_page_layout(page, page_number=idx + 1))

            native_chars = sum(len("".join(b.text.split())) for p in pages for b in p.blocks)
            metadata: Dict[str, Any] = {
                "source_file": path.name,
                "native_char_count": native_chars,
            }

            if native_chars < int(cfg.MIN_NATIVE_TEXT_LENGTH) and ocr_fallback:
                metadata["ocr_fallback_checked"] = True
                if ocr_extractor.is_available():
                    rendered_images: List[Image.Image] = []
                    try:
                        rendered_images = pdf_extractor.render_pdf_pages_to_images(path)
                        ocr_pages: List[LayoutPage] = []
                        ocr_warnings: List[str] = []
                        for p_idx, img in enumerate(rendered_images):
                            ocr_doc = self.extract_from_image(
                                img,
                                page_number=p_idx + 1,
                                allow_graceful_ocr_failure=True,
                            )
                            if ocr_doc.pages:
                                ocr_pages.append(ocr_doc.pages[0])
                            if ocr_doc.metadata.get("error"):
                                ocr_warnings.append(str(ocr_doc.metadata["error"]))
                        ocr_chars = sum(len("".join(b.text.split())) for p in ocr_pages for b in p.blocks)
                        if ocr_chars > native_chars:
                            if ocr_warnings:
                                metadata["warnings"] = ocr_warnings
                            return LayoutDocument(
                                total_pages=len(ocr_pages),
                                pages=ocr_pages,
                                extraction_method="pymupdf+tesseract",
                                metadata=metadata,
                            )
                    except Exception as ocr_exc:
                        logger.warning("Scanned PDF OCR layout fallback failed gracefully: %s", ocr_exc)
                        metadata.setdefault("warnings", []).append(f"OCR fallback failed: {ocr_exc}")
                    finally:
                        for img in rendered_images:
                            try:
                                img.close()
                            except Exception:
                                pass
                else:
                    metadata["ocr_available"] = False
                    if native_chars == 0:
                        metadata.setdefault("warnings", []).append(
                            "No native text found and Tesseract OCR is unavailable."
                        )

            return LayoutDocument(
                total_pages=len(pages),
                pages=pages,
                extraction_method="pymupdf",
                metadata=metadata,
            )
        except LayoutExtractionError:
            raise
        except Exception as exc:
            logger.error("Unexpected PyMuPDF layout failure for '%s': %s", path.name, exc, exc_info=True)
            raise LayoutExtractionError(
                f"Failed to extract layout from PDF '{path.name}': {exc}",
                error_code="INVALID_PDF",
            ) from exc
        finally:
            doc.close()

    # -------------------------------------------------------------------------
    # OCR Layout Extraction
    # -------------------------------------------------------------------------

    def _build_page_from_tesseract_data(
        self,
        ocr_data: Dict[str, List[Any]],
        *,
        page_number: int,
        width: float,
        height: float,
    ) -> LayoutPage:
        """
        Groups `pytesseract.image_to_data(Output.DICT)` rows by Tesseract's
        `(block_num)` and `(block_num, par_num, line_num)` hierarchy into
        normalized `LayoutBlock`, `LayoutLine`, and `LayoutWord` structures.
        """
        texts = ocr_data.get("text", [])
        n_items = len(texts)

        block_nums = ocr_data.get("block_num", [1] * n_items)
        par_nums = ocr_data.get("par_num", [1] * n_items)
        line_nums = ocr_data.get("line_num", [1] * n_items)
        word_nums = ocr_data.get("word_num", list(range(1, n_items + 1)))
        lefts = ocr_data.get("left", [0] * n_items)
        tops = ocr_data.get("top", [0] * n_items)
        widths = ocr_data.get("width", [0] * n_items)
        heights = ocr_data.get("height", [0] * n_items)
        confs = ocr_data.get("conf", [-1] * n_items)
        levels = ocr_data.get("level", [5] * n_items)

        grouped_lines: Dict[int, Dict[Tuple[int, int], List[Tuple[int, LayoutWord]]]] = {}

        for i in range(n_items):
            raw_txt = str(texts[i] if i < len(texts) else "").strip()
            if not raw_txt:
                continue
            lvl = int(levels[i]) if i < len(levels) and levels[i] is not None else 5
            if lvl < 5 and len(levels) == n_items:
                # Word entries in Tesseract TSV/DICT are level 5; skip container rows if text leaked
                continue

            x0 = float(lefts[i])
            y0 = float(tops[i])
            w = max(float(widths[i]), 0.0)
            h = max(float(heights[i]), 0.0)
            bbox = BoundingBox.from_raw(x0, y0, x0 + w, y0 + h, width, height)

            conf_val: Optional[float] = None
            raw_conf = confs[i] if i < len(confs) else -1
            try:
                parsed_conf = float(raw_conf)
                if parsed_conf >= 0.0:
                    conf_val = round(min(max(parsed_conf / 100.0, 0.0), 1.0), 4)
            except (TypeError, ValueError):
                conf_val = None

            b_id = int(block_nums[i])
            p_id = int(par_nums[i])
            l_id = int(line_nums[i])
            w_id = int(word_nums[i]) if i < len(word_nums) else i

            word_obj = LayoutWord(text=raw_txt, bbox=bbox, confidence=conf_val)
            grouped_lines.setdefault(b_id, {}).setdefault((p_id, l_id), []).append((w_id, word_obj))

        layout_blocks: List[LayoutBlock] = []
        for b_num in sorted(grouped_lines.keys()):
            lines_map = grouped_lines[b_num]
            block_lines: List[LayoutLine] = []
            for par_line_key in sorted(lines_map.keys()):
                indexed_words = sorted(lines_map[par_line_key], key=lambda pair: (pair[0], pair[1].bbox.x0))
                line_words = [pair[1] for pair in indexed_words]
                if not line_words:
                    continue
                line_text = " ".join(w.text for w in line_words)
                line_bbox = BoundingBox.merge([w.bbox for w in line_words])
                block_lines.append(LayoutLine(text=line_text, bbox=line_bbox, words=line_words))

            if not block_lines:
                continue
            block_bbox = BoundingBox.merge([ln.bbox for ln in block_lines])
            block_text = "\n".join(ln.text for ln in block_lines)
            layout_blocks.append(
                LayoutBlock(
                    block_id=f"p{page_number}_b{len(layout_blocks)}",
                    page_number=page_number,
                    text=block_text,
                    bbox=block_bbox,
                    block_type="text",
                    lines=block_lines,
                )
            )

        page = LayoutPage(
            page_number=page_number,
            width=float(width),
            height=float(height),
            blocks=layout_blocks,
        )
        return self._finalize_page(page)

    def extract_from_image(
        self,
        image_or_path: Union[str, Path, Image.Image],
        *,
        page_number: int = 1,
        allow_graceful_ocr_failure: bool = True,
    ) -> LayoutDocument:
        """
        Extracts normalized layout from a Pillow image or raster image file using
        `pytesseract.image_to_data(..., output_type=Output.DICT)`.
        Rejects unsupported image formats cleanly and degrades gracefully if
        Tesseract is unavailable or OCR fails.
        """
        image_name = "in_memory_image"
        opened_locally = False

        if isinstance(image_or_path, (str, Path)):
            path = Path(image_or_path)
            image_name = path.name
            if not path.exists() or not path.is_file():
                raise LayoutExtractionError(
                    f"Image file not found at: {path}",
                    error_code="FILE_NOT_FOUND",
                )
            ext = path.suffix.lower()
            if ext not in SUPPORTED_IMAGE_EXTENSIONS:
                raise LayoutExtractionError(
                    f"Unsupported image extension '{ext}'. Allowed: {sorted(SUPPORTED_IMAGE_EXTENSIONS)}",
                    error_code="UNSUPPORTED_IMAGE_FORMAT",
                )
            try:
                cfg = get_settings()
                image = Image.open(str(path))
                if (int(image.width) * int(image.height)) > int(cfg.MAX_IMAGE_PIXELS):
                    image.close()
                    raise LayoutExtractionError(
                        f"Image dimensions ({image.width}x{image.height}) exceed safe pixel limit.",
                        error_code="IMAGE_PIXEL_LIMIT_EXCEEDED",
                    )
                image.load()
                opened_locally = True
            except LayoutExtractionError:
                raise
            except Image.DecompressionBombError as exc:
                raise LayoutExtractionError(
                    f"Image '{path.name}' exceeds maximum pixel limit: {exc}",
                    error_code="IMAGE_PIXEL_LIMIT_EXCEEDED",
                ) from exc
            except (UnidentifiedImageError, OSError, ValueError) as exc:
                raise LayoutExtractionError(
                    f"Invalid or corrupted image file '{path.name}': {exc}",
                    error_code="UNSUPPORTED_IMAGE_FORMAT",
                ) from exc

            img_format = (image.format or "").upper()
            if img_format and img_format not in SUPPORTED_IMAGE_FORMATS:
                if opened_locally:
                    image.close()
                raise LayoutExtractionError(
                    f"Unsupported image format '{img_format}'. Allowed: {sorted(SUPPORTED_IMAGE_FORMATS)}",
                    error_code="UNSUPPORTED_IMAGE_FORMAT",
                )
        elif isinstance(image_or_path, Image.Image):
            image = image_or_path
            if image.format and image.format.upper() not in SUPPORTED_IMAGE_FORMATS:
                raise LayoutExtractionError(
                    f"Unsupported image format '{image.format}'. Allowed: {sorted(SUPPORTED_IMAGE_FORMATS)}",
                    error_code="UNSUPPORTED_IMAGE_FORMAT",
                )
        else:
            raise LayoutExtractionError(
                "Expected a file path or PIL.Image.Image instance.",
                error_code="UNSUPPORTED_IMAGE_FORMAT",
            )

        prepared_image = image
        prepared_copy = False
        try:
            transposed = ImageOps.exif_transpose(image)
            if transposed is not None and transposed is not image:
                prepared_image = transposed
                prepared_copy = True
        except Exception:
            prepared_image = image

        try:
            cfg = get_settings()
            width, height = float(prepared_image.width), float(prepared_image.height)
            if not ocr_extractor.is_available():
                msg = "Tesseract OCR is not installed or unavailable."
                if not allow_graceful_ocr_failure:
                    raise LayoutExtractionError(msg, error_code="OCR_UNAVAILABLE")
                logger.warning("OCR layout unavailable for '%s': %s", image_name, msg)
                empty_page = LayoutPage(page_number=page_number, width=width, height=height)
                return LayoutDocument(
                    total_pages=1,
                    pages=[empty_page],
                    extraction_method="ocr_unavailable",
                    metadata={"source_file": image_name, "ocr_available": False, "error": msg},
                )

            try:
                ocr_data = pytesseract.image_to_data(
                    prepared_image,
                    lang=cfg.OCR_LANGUAGE,
                    output_type=pytesseract.Output.DICT,
                    timeout=float(getattr(cfg, "OCR_TIMEOUT_SECONDS", 30.0)),
                )
            except Exception as exc:
                msg = f"Tesseract OCR layout extraction failed: {exc}"
                if not allow_graceful_ocr_failure:
                    raise LayoutExtractionError(msg, error_code="OCR_FAILED") from exc
                logger.warning("Graceful OCR layout failure for '%s': %s", image_name, exc)
                empty_page = LayoutPage(page_number=page_number, width=width, height=height)
                return LayoutDocument(
                    total_pages=1,
                    pages=[empty_page],
                    extraction_method="ocr_failed",
                    metadata={"source_file": image_name, "ocr_available": True, "error": msg},
                )

            layout_page = self._build_page_from_tesseract_data(
                ocr_data or {},
                page_number=page_number,
                width=width,
                height=height,
            )
            return LayoutDocument(
                total_pages=1,
                pages=[layout_page],
                extraction_method="tesseract",
                metadata={"source_file": image_name, "ocr_available": True},
            )
        finally:
            if prepared_copy:
                try:
                    prepared_image.close()
                except Exception:
                    pass
            if opened_locally:
                image.close()

    # -------------------------------------------------------------------------
    # Unified Entry Point
    # -------------------------------------------------------------------------

    def extract_layout(
        self,
        file_path: Union[str, Path],
        *,
        mime_type: Optional[str] = None,
        safe: bool = False,
    ) -> Optional[LayoutDocument]:
        """
        Detects document format (PDF vs accepted raster image) and returns a normalized
        `LayoutDocument`. When `safe=True`, logs predictable extraction errors and returns
        `None` instead of raising so text-only fallbacks never break.
        """
        try:
            path = Path(file_path)
            if not path.exists() or not path.is_file():
                raise LayoutExtractionError(
                    f"Document file not found at: {path}",
                    error_code="FILE_NOT_FOUND",
                )

            ext = path.suffix.lower()
            normalized_mime = (mime_type or "").lower().split(";")[0].strip()

            if normalized_mime == "image/jpg":
                normalized_mime = "image/jpeg"

            is_pdf = normalized_mime == "application/pdf" or ext == ".pdf"
            is_supported_image = (
                normalized_mime in {"image/png", "image/jpeg"} or ext in SUPPORTED_IMAGE_EXTENSIONS
            )

            if is_pdf:
                if normalized_mime and normalized_mime != "application/pdf":
                    raise LayoutExtractionError(
                        f"Unsupported MIME type '{mime_type}' for PDF document.",
                        error_code="UNSUPPORTED_FILE_FORMAT",
                    )
                if ext and ext not in SUPPORTED_EXTENSIONS:
                    raise LayoutExtractionError(
                        f"Unsupported file extension '{ext}'.",
                        error_code="UNSUPPORTED_FILE_FORMAT",
                    )
                return self.extract_from_pdf(path)

            if is_supported_image:
                if normalized_mime and normalized_mime not in SUPPORTED_MIME_TYPES:
                    raise LayoutExtractionError(
                        f"Unsupported image MIME type '{mime_type}'.",
                        error_code="UNSUPPORTED_IMAGE_FORMAT",
                    )
                return self.extract_from_image(path)

            raise LayoutExtractionError(
                f"Unsupported document format (ext='{ext}', mime_type='{mime_type}').",
                error_code="UNSUPPORTED_FILE_FORMAT",
            )
        except LayoutExtractionError as err:
            if safe:
                logger.warning("Safe layout extraction fallback triggered: %s", err.message)
                return None
            raise


# Singleton instance
layout_extractor = LayoutExtractor()

