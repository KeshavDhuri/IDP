import React, { useState } from 'react';
import {
  Search,
  Filter,
  RefreshCw,
  FileText,
  UploadCloud,
  X,
  ArrowUpDown,
  ArrowUp,
  ArrowDown,
  ChevronLeft,
  ChevronRight,
  Cpu,
  RotateCcw,
  GitBranch,
  Archive,
  ArchiveRestore,
  Trash2,
  HelpCircle,
  CheckCircle2,
  AlertCircle,
  Download,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import { Card } from '../ui/Card';
import { Input } from '../ui/Input';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { SkeletonTableRow } from '../ui/Skeleton';
import { DocumentRow } from './DocumentRow';
import { DOCUMENT_CATEGORIES } from '../classification/DocumentTypeBadge';
import { WORKFLOW_STATUS_META, WORKFLOW_QUEUES } from '../workflows/WorkflowBadge';

const PAGE_SIZE_OPTIONS = [10, 25, 50, 100];

const SEARCH_SCOPES = [
  { value: 'all', label: 'All Content' },
  { value: 'filename', label: 'Filename Only' },
  { value: 'text', label: 'Extracted Text' },
  { value: 'fields', label: 'Structured Fields' },
];

const JOB_STATUS_OPTIONS = [
  { value: 'queued', label: 'Queued' },
  { value: 'running', label: 'Running' },
  { value: 'retry_scheduled', label: 'Retry Scheduled' },
  { value: 'succeeded', label: 'Succeeded' },
  { value: 'failed', label: 'Failed' },
  { value: 'cancelled', label: 'Cancelled' },
];

export function DocumentTable({
  documents = [],
  total = 0,
  isLoading = false,
  searchInput = '',
  onSearchInputChange,
  onClearSearch,
  filters = {},
  onFilterChange,
  onResetFilters,
  sortBy = 'created_at',
  sortOrder = 'desc',
  onSortChange,
  page = 1,
  limit = 25,
  onPageChange,
  onLimitChange,
  selectedIds = [],
  onToggleSelect,
  onToggleSelectPage,
  onClearSelection,
  onBulkAction,
  onOpenExport,
  isBulkLoading = false,
  bulkSummary = null,
  onDismissBulkSummary,
  onRefresh,
  onProcess,
  onClassify,
  onRoute,
  onExtract,
  onRename,
  onArchive,
  onRestore,
  onDelete,
  processingDocId,
  classifyingDocId,
  routingDocId,
  extractingDocId,
  mutatingDocId,
}) {
  const [showFilters, setShowFilters] = useState(false);
  const [showSyntaxHelp, setShowSyntaxHelp] = useState(false);

  const selectedSet = new Set(selectedIds);
  const currentPageIds = documents.map((d) => d.id);
  const allCurrentPageSelected =
    currentPageIds.length > 0 && currentPageIds.every((id) => selectedSet.has(id));

  const totalPages = Math.max(1, Math.ceil((total || 0) / Math.max(limit, 1)));
  const startIdx = total === 0 ? 0 : (page - 1) * limit + 1;
  const endIdx = Math.min(total, (page - 1) * limit + documents.length);

  const activeChips = [];
  if (filters.document_type) activeChips.push({ key: 'document_type', label: `Category: ${filters.document_type}` });
  if (filters.status) activeChips.push({ key: 'status', label: `Status: ${filters.status}` });
  if (filters.workflow_status) activeChips.push({ key: 'workflow_status', label: `Workflow: ${filters.workflow_status}` });
  if (filters.assigned_queue) activeChips.push({ key: 'assigned_queue', label: `Queue: ${filters.assigned_queue}` });
  if (filters.job_status) activeChips.push({ key: 'job_status', label: `Job: ${filters.job_status}` });
  if (filters.file_format) activeChips.push({ key: 'file_format', label: `Format: ${filters.file_format.toUpperCase()}` });
  if (filters.extraction_method) activeChips.push({ key: 'extraction_method', label: `Method: ${filters.extraction_method}` });
  if (filters.review_filter) activeChips.push({ key: 'review_filter', label: `Review: ${filters.review_filter.replace(/_/g, ' ')}` });
  if (filters.confidence_min !== '' && filters.confidence_min !== undefined) activeChips.push({ key: 'confidence_min', label: `Conf >= ${filters.confidence_min}` });
  if (filters.confidence_max !== '' && filters.confidence_max !== undefined) activeChips.push({ key: 'confidence_max', label: `Conf <= ${filters.confidence_max}` });
  if (filters.date_from) activeChips.push({ key: 'date_from', label: `From: ${filters.date_from}` });
  if (filters.date_to) activeChips.push({ key: 'date_to', label: `To: ${filters.date_to}` });

  const renderSortIcon = (field) => {
    if (sortBy !== field) return <ArrowUpDown className="w-3 h-3 text-ink-muted" aria-hidden="true" />;
    return sortOrder === 'asc' ? (
      <ArrowUp className="w-3 h-3 text-accent" aria-hidden="true" />
    ) : (
      <ArrowDown className="w-3 h-3 text-accent" aria-hidden="true" />
    );
  };

  const hasAnyActiveFilter =
    Boolean(searchInput.trim()) || activeChips.length > 0 || filters.archived !== 'active';

  const selectClass =
    'bg-panel border border-edge-strong/75 hover:border-edge-strong rounded-md px-2.5 py-1.5 text-xs text-ink focus:outline-none focus:ring-2 focus:ring-accent-secondary/35 focus:border-accent-secondary';

  return (
    <Card className="p-0 overflow-hidden">
      {/* Unified Search & Repository Filter Toolbar */}
      <div className="p-4 border-b border-edge bg-subtle space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          {/* Search Input + Scope */}
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 flex-1 max-w-2xl">
            <div className="relative flex-1">
              <Input
                placeholder="Search filename, OCR text, or field:value..."
                value={searchInput}
                onChange={(e) => onSearchInputChange && onSearchInputChange(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape' && onClearSearch) onClearSearch();
                }}
                aria-label="Search documents"
                leftIcon={<Search className="w-4 h-4" />}
              />
              {searchInput && onClearSearch && (
                <button
                  type="button"
                  onClick={onClearSearch}
                  aria-label="Clear search"
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-ink-muted hover:text-ink p-1 rounded"
                >
                  <X className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              )}
            </div>

            <select
              value={filters.search_scope || 'all'}
              onChange={(e) => onFilterChange && onFilterChange('search_scope', e.target.value)}
              aria-label="Search scope"
              className={`${selectClass} py-2`}
            >
              {SEARCH_SCOPES.map((sc) => (
                <option key={sc.value} value={sc.value}>
                  {sc.label}
                </option>
              ))}
            </select>

            <Button
              size="sm"
              variant="ghost"
              onClick={() => setShowSyntaxHelp((prev) => !prev)}
              title="Search syntax help"
              aria-label="Toggle search syntax help"
              leftIcon={<HelpCircle className="w-4 h-4" />}
            />
          </div>

          {/* Archive Switch, Filter Toggle, Export & Refresh */}
          <div className="flex flex-wrap items-center gap-2">
            <div
              role="group"
              aria-label="Archive filter"
              className="inline-flex rounded-md border border-edge bg-panel p-0.5 text-xs"
            >
              {[
                { id: 'active', label: 'Active' },
                { id: 'archived', label: 'Archived' },
                { id: 'all', label: 'All' },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => onFilterChange && onFilterChange('archived', tab.id)}
                  className={`px-2.5 py-1 rounded font-medium transition-colors duration-150 ${
                    (filters.archived || 'active') === tab.id
                      ? 'bg-accent text-on-accent font-semibold'
                      : 'text-ink-secondary hover:text-ink'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <Button
              size="sm"
              variant={showFilters || activeChips.length > 0 ? 'secondary' : 'outline'}
              onClick={() => setShowFilters((prev) => !prev)}
              leftIcon={<Filter className="w-3.5 h-3.5" />}
            >
              Filters{activeChips.length > 0 ? ` (${activeChips.length})` : ''}
            </Button>

            {onOpenExport && (
              <Button
                size="sm"
                variant="outline"
                onClick={() => onOpenExport('filtered')}
                leftIcon={<Download className="w-3.5 h-3.5" />}
                title="Export all matching filtered documents (CSV, JSON, Excel)"
              >
                Export
              </Button>
            )}

            {onRefresh && (
              <Button
                size="sm"
                variant="outline"
                onClick={onRefresh}
                isLoading={isLoading}
                aria-label="Refresh documents"
                title="Refresh documents"
                leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
              />
            )}
          </div>
        </div>

        {/* Search Syntax Quick Hints */}
        {showSyntaxHelp && (
          <div className="p-2.5 rounded-md bg-panel border border-edge text-xs text-ink-secondary flex flex-wrap items-center gap-2">
            <span className="font-semibold text-ink">Search Syntax:</span>
            {[
              'invoice',
              'INV-2026-001',
              'invoice_number:INV-2026-001',
              'skills:SQL',
              'vendor_name:"ABC Industries"',
              'type:invoice',
              'queue:"Human Review"',
              'ext:pdf',
            ].map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => onSearchInputChange && onSearchInputChange(example)}
                className="font-mono text-[11px] px-2 py-0.5 rounded bg-subtle border border-edge hover:border-accent text-ink transition-colors"
              >
                {example}
              </button>
            ))}
          </div>
        )}

        {/* Collapsible Compact Advanced Filters */}
        {showFilters && (
          <div className="p-3 rounded-md bg-panel border border-edge grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
            <select
              value={filters.document_type || ''}
              onChange={(e) => onFilterChange('document_type', e.target.value)}
              aria-label="Filter by category"
              className={selectClass}
            >
              <option value="">All Categories</option>
              {DOCUMENT_CATEGORIES.map((cat) => (
                <option key={cat.value} value={cat.value}>{cat.label}</option>
              ))}
            </select>

            <select
              value={filters.status || ''}
              onChange={(e) => onFilterChange('status', e.target.value)}
              aria-label="Filter by processing status"
              className={selectClass}
            >
              <option value="">All Processing Statuses</option>
              <option value="uploaded">Uploaded</option>
              <option value="processing">Processing</option>
              <option value="completed">Completed</option>
              <option value="failed">Failed</option>
            </select>

            <select
              value={filters.workflow_status || ''}
              onChange={(e) => onFilterChange('workflow_status', e.target.value)}
              aria-label="Filter by workflow status"
              className={selectClass}
            >
              <option value="">All Workflow Statuses</option>
              {Object.entries(WORKFLOW_STATUS_META).map(([k, meta]) => (
                <option key={k} value={k}>{meta.label}</option>
              ))}
            </select>

            <select
              value={filters.assigned_queue || ''}
              onChange={(e) => onFilterChange('assigned_queue', e.target.value)}
              aria-label="Filter by assigned queue"
              className={selectClass}
            >
              <option value="">All Queues</option>
              {WORKFLOW_QUEUES.map((q) => (
                <option key={q} value={q}>{q}</option>
              ))}
            </select>

            <select
              value={filters.job_status || ''}
              onChange={(e) => onFilterChange('job_status', e.target.value)}
              aria-label="Filter by current job status"
              className={selectClass}
            >
              <option value="">Any Latest Job Status</option>
              {JOB_STATUS_OPTIONS.map((j) => (
                <option key={j.value} value={j.value}>{j.label}</option>
              ))}
            </select>

            <select
              value={filters.file_format || ''}
              onChange={(e) => onFilterChange('file_format', e.target.value)}
              aria-label="Filter by file format"
              className={selectClass}
            >
              <option value="">All File Formats</option>
              <option value="pdf">PDF</option>
              <option value="png">PNG</option>
              <option value="jpeg">JPEG</option>
            </select>

            <select
              value={filters.review_filter || ''}
              onChange={(e) => onFilterChange('review_filter', e.target.value)}
              aria-label="Filter by review criteria"
              className={selectClass}
            >
              <option value="">All Review States</option>
              <option value="classification_review">Classification Needs Review</option>
              <option value="classification_verified">Classification Manually Verified</option>
              <option value="unclassified">Unclassified Documents</option>
              <option value="fields_review">Has Fields Needing Review</option>
              <option value="edited_fields">Has Edited Fields</option>
              <option value="approved_fields">Has Approved Fields</option>
              <option value="reprocess_review">Review Required After Reprocess</option>
            </select>

            <select
              value={filters.extraction_method || ''}
              onChange={(e) => onFilterChange('extraction_method', e.target.value)}
              aria-label="Filter by extraction method"
              className={selectClass}
            >
              <option value="">All Extraction Methods</option>
              <option value="pymupdf">Native PDF (PyMuPDF)</option>
              <option value="tesseract">Tesseract OCR</option>
              <option value="rule_based">Rule-Based Fields</option>
              <option value="hybrid">Hybrid AI + Rules</option>
              <option value="ai">AI Extraction</option>
            </select>

            <div className="flex items-center gap-1.5">
              <input
                type="number"
                min="0"
                max="1"
                step="0.05"
                placeholder="Min Conf (0-1)"
                value={filters.confidence_min ?? ''}
                onChange={(e) => onFilterChange('confidence_min', e.target.value)}
                aria-label="Minimum confidence"
                className={`${selectClass} w-full`}
              />
              <input
                type="number"
                min="0"
                max="1"
                step="0.05"
                placeholder="Max Conf"
                value={filters.confidence_max ?? ''}
                onChange={(e) => onFilterChange('confidence_max', e.target.value)}
                aria-label="Maximum confidence"
                className={`${selectClass} w-full`}
              />
            </div>

            <div className="flex items-center gap-1.5 sm:col-span-2">
              <input
                type="date"
                value={filters.date_from || ''}
                onChange={(e) => onFilterChange('date_from', e.target.value)}
                aria-label="Upload date from"
                className={`${selectClass} w-full`}
              />
              <span className="text-ink-muted">to</span>
              <input
                type="date"
                value={filters.date_to || ''}
                onChange={(e) => onFilterChange('date_to', e.target.value)}
                aria-label="Upload date to"
                className={`${selectClass} w-full`}
              />
            </div>

            <div className="flex items-center justify-end">
              {hasAnyActiveFilter && onResetFilters && (
                <Button size="xs" variant="ghost" onClick={onResetFilters}>
                  Reset All Filters
                </Button>
              )}
            </div>
          </div>
        )}

        {/* Active Filter Chips & Result Summary */}
        {(activeChips.length > 0 || searchInput.trim()) && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex flex-wrap items-center gap-1.5">
              {searchInput.trim() && (
                <Badge variant="brand" size="xs">
                  <span>Query: "{searchInput.trim()}"</span>
                  <button
                    type="button"
                    onClick={onClearSearch}
                    aria-label="Remove search filter"
                    className="ml-1 hover:text-ink"
                  >
                    <X className="w-3 h-3" aria-hidden="true" />
                  </button>
                </Badge>
              )}
              {activeChips.map((chip) => (
                <Badge key={chip.key} variant="default" size="xs">
                  <span>{chip.label}</span>
                  <button
                    type="button"
                    onClick={() => onFilterChange(chip.key, '')}
                    aria-label={`Remove ${chip.label}`}
                    className="ml-1 hover:text-ink"
                  >
                    <X className="w-3 h-3" aria-hidden="true" />
                  </button>
                </Badge>
              ))}
              {hasAnyActiveFilter && onResetFilters && (
                <button
                  type="button"
                  onClick={onResetFilters}
                  className="text-xs text-ink-muted hover:text-ink underline ml-1"
                >
                  Clear all
                </button>
              )}
            </div>
            <span className="text-xs font-mono tabular-nums text-ink-muted">
              {total} matching result{total === 1 ? '' : 's'}
            </span>
          </div>
        )}
      </div>

      {/* Bulk Action Toolbar */}
      {selectedIds.length > 0 && (
        <div className="px-4 py-2.5 border-b border-accent/30 bg-subtle flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs">
            <Badge variant="brand" size="xs">
              {selectedIds.length} selected
            </Badge>
            <span className="text-xs text-ink-secondary">
              Bulk actions apply only to checked documents
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {(filters.archived || 'active') !== 'archived' && (
              <>
                <Button
                  size="xs"
                  variant="primary"
                  isLoading={isBulkLoading}
                  onClick={() => onBulkAction && onBulkAction('process')}
                  leftIcon={<Cpu className="w-3 h-3" />}
                >
                  Process Selected
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  isLoading={isBulkLoading}
                  onClick={() => onBulkAction && onBulkAction('retry')}
                  leftIcon={<RotateCcw className="w-3 h-3" />}
                >
                  Retry Failed
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  isLoading={isBulkLoading}
                  onClick={() => onBulkAction && onBulkAction('route')}
                  leftIcon={<GitBranch className="w-3 h-3" />}
                >
                  Re-Route
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  isLoading={isBulkLoading}
                  onClick={() => onBulkAction && onBulkAction('archive')}
                  leftIcon={<Archive className="w-3 h-3" />}
                >
                  Archive
                </Button>
              </>
            )}

            {(filters.archived === 'archived' || filters.archived === 'all') && (
              <Button
                size="xs"
                variant="outline"
                isLoading={isBulkLoading}
                onClick={() => onBulkAction && onBulkAction('restore')}
                leftIcon={<ArchiveRestore className="w-3 h-3" />}
              >
                Restore
              </Button>
            )}

            <Button
              size="xs"
              variant="outline"
              isLoading={isBulkLoading}
              onClick={() => onBulkAction && onBulkAction('delete')}
              leftIcon={<Trash2 className="w-3 h-3 text-status-danger" />}
            >
              Delete ({selectedIds.length})
            </Button>

            {onOpenExport && (
              <Button
                size="xs"
                variant="outline"
                onClick={() => onOpenExport('selected')}
                leftIcon={<Download className="w-3 h-3" />}
              >
                Export ({selectedIds.length})
              </Button>
            )}

            <Button size="xs" variant="ghost" onClick={onClearSelection}>
              Clear
            </Button>
          </div>
        </div>
      )}

      {/* Bulk Outcome Summary */}
      {bulkSummary && (
        <div className="px-4 py-2.5 border-b border-edge bg-subtle flex flex-col gap-1.5 text-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              {bulkSummary.failed_count === 0 ? (
                <CheckCircle2 className="w-4 h-4 text-status-success" aria-hidden="true" />
              ) : (
                <AlertCircle className="w-4 h-4 text-status-warning" aria-hidden="true" />
              )}
              <span className="font-semibold text-ink capitalize">
                Bulk {bulkSummary.action}: {bulkSummary.succeeded_count} succeeded, {bulkSummary.failed_count} failed
              </span>
            </div>
            {onDismissBulkSummary && (
              <button
                type="button"
                onClick={onDismissBulkSummary}
                aria-label="Dismiss bulk summary"
                className="text-ink-muted hover:text-ink p-0.5"
              >
                <X className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            )}
          </div>
          {bulkSummary.failed_count > 0 && Array.isArray(bulkSummary.results) && (
            <div className="flex flex-wrap gap-2 pl-6 text-xs text-status-danger">
              {bulkSummary.results
                .filter((r) => r.status === 'failed')
                .slice(0, 6)
                .map((r) => (
                  <span key={r.document_id} className="font-mono">
                    #{r.document_id}: {r.message}
                  </span>
                ))}
            </div>
          )}
        </div>
      )}

      {/* Repository View: Mobile Card Ledger (<md) + Desktop Table (md+) */}
      <div>
        {isLoading && documents.length === 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse" aria-busy="true">
              <tbody>
                <SkeletonTableRow columns={7} />
                <SkeletonTableRow columns={7} />
                <SkeletonTableRow columns={7} />
                <SkeletonTableRow columns={7} />
              </tbody>
            </table>
          </div>
        ) : documents.length === 0 ? (
          <div className="p-10 text-center space-y-3">
            <FileText className="w-8 h-8 text-ink-muted mx-auto" aria-hidden="true" />
            <div className="space-y-1">
              <h2 className="text-sm font-semibold text-ink">No documents found</h2>
              <p className="text-xs text-ink-muted max-w-sm mx-auto">
                {hasAnyActiveFilter
                  ? 'No documents match your active search query or filter criteria.'
                  : 'Get started by uploading your first document to the repository.'}
              </p>
            </div>
            {hasAnyActiveFilter && onResetFilters ? (
              <Button size="sm" variant="outline" onClick={onResetFilters}>
                Reset Filters
              </Button>
            ) : (
              <Link to="/upload">
                <Button size="sm" variant="primary" leftIcon={<UploadCloud className="w-4 h-4" />}>
                  Upload Document
                </Button>
              </Link>
            )}
          </div>
        ) : (
          <>
            {/* Mobile Archival Card Ledger (exposes status, confidence, workflow & actions without horizontal scroll) */}
            <div className="md:hidden">
              <div className="px-3.5 py-2 border-b border-edge bg-subtle flex items-center justify-between text-xs text-ink-muted">
                <label className="inline-flex items-center gap-2 font-medium cursor-pointer">
                  <input
                    type="checkbox"
                    checked={allCurrentPageSelected}
                    onChange={() => onToggleSelectPage && onToggleSelectPage(currentPageIds)}
                    aria-label="Select all documents on current page (mobile)"
                    className="rounded border-edge-strong bg-panel text-accent focus:ring-accent-secondary cursor-pointer"
                  />
                  <span>Select all on page</span>
                </label>
                <span className="font-mono tabular-nums">{documents.length} items</span>
              </div>
              <div className="divide-y divide-edge">
                {documents.map((doc) => (
                  <DocumentRow
                    key={doc.id}
                    document={doc}
                    layout="card"
                    isSelected={selectedSet.has(doc.id)}
                    onToggleSelect={onToggleSelect}
                    onProcess={onProcess}
                    onClassify={onClassify}
                    onRoute={onRoute}
                    onExtract={onExtract}
                    onRename={onRename}
                    onArchive={onArchive}
                    onRestore={onRestore}
                    onDelete={onDelete}
                    isProcessing={processingDocId === doc.id}
                    isClassifying={classifyingDocId === doc.id}
                    isRouting={routingDocId === doc.id}
                    isExtracting={extractingDocId === doc.id}
                    isMutating={mutatingDocId === doc.id}
                  />
                ))}
              </div>
            </div>

            {/* Desktop Ledger Table (md+) */}
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-edge bg-subtle text-ink-muted font-semibold uppercase tracking-wider text-[11px]">
                    <th className="py-2.5 pl-4 pr-2 w-8">
                      <input
                        type="checkbox"
                        checked={allCurrentPageSelected}
                        onChange={() => onToggleSelectPage && onToggleSelectPage(currentPageIds)}
                        title="Select all documents on current page"
                        aria-label="Select all documents on current page"
                        className="rounded border-edge-strong bg-panel text-accent focus:ring-accent-secondary cursor-pointer"
                      />
                    </th>
                    <th className="py-2.5 px-3">
                      <button
                        type="button"
                        onClick={() => onSortChange && onSortChange('filename')}
                        className="inline-flex items-center gap-1 hover:text-ink uppercase"
                      >
                        Document File {renderSortIcon('filename')}
                      </button>
                    </th>
                    <th className="py-2.5 px-3">
                      <button
                        type="button"
                        onClick={() => onSortChange && onSortChange('classification_confidence')}
                        className="inline-flex items-center gap-1 hover:text-ink uppercase"
                      >
                        Classification {renderSortIcon('classification_confidence')}
                      </button>
                    </th>
                    <th className="py-2.5 px-3">
                      <button
                        type="button"
                        onClick={() => onSortChange && onSortChange('status')}
                        className="inline-flex items-center gap-1 hover:text-ink uppercase"
                      >
                        Status &amp; Workflow {renderSortIcon('status')}
                      </button>
                    </th>
                    <th className="py-2.5 px-3 text-right">
                      <button
                        type="button"
                        onClick={() => onSortChange && onSortChange('file_size')}
                        className="inline-flex items-center gap-1 hover:text-ink uppercase"
                      >
                        Size {renderSortIcon('file_size')}
                      </button>
                    </th>
                    <th className="py-2.5 px-3">
                      <button
                        type="button"
                        onClick={() => onSortChange && onSortChange('created_at')}
                        className="inline-flex items-center gap-1 hover:text-ink uppercase"
                      >
                        Date Ingested {renderSortIcon('created_at')}
                      </button>
                    </th>
                    <th className="py-2.5 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {documents.map((doc) => (
                    <DocumentRow
                      key={doc.id}
                      document={doc}
                      layout="table"
                      isSelected={selectedSet.has(doc.id)}
                      onToggleSelect={onToggleSelect}
                      onProcess={onProcess}
                      onClassify={onClassify}
                      onRoute={onRoute}
                      onExtract={onExtract}
                      onRename={onRename}
                      onArchive={onArchive}
                      onRestore={onRestore}
                      onDelete={onDelete}
                      isProcessing={processingDocId === doc.id}
                      isClassifying={classifyingDocId === doc.id}
                      isRouting={routingDocId === doc.id}
                      isExtracting={extractingDocId === doc.id}
                      isMutating={mutatingDocId === doc.id}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>

      {/* Server-Side Pagination Footer */}
      <div className="py-3 px-4 border-t border-edge bg-subtle flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-ink-muted">
        <div className="flex items-center gap-3">
          <span>
            Showing <strong className="text-ink font-mono tabular-nums">{startIdx}-{endIdx}</strong> of{' '}
            <strong className="text-ink font-mono tabular-nums">{total}</strong> documents
          </span>
          <select
            value={limit}
            onChange={(e) => onLimitChange && onLimitChange(Number(e.target.value))}
            aria-label="Rows per page"
            className="bg-panel border border-edge-strong/75 rounded px-2 py-1 text-xs text-ink"
          >
            {PAGE_SIZE_OPTIONS.map((sz) => (
              <option key={sz} value={sz}>
                {sz} / page
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2">
          {searchInput.trim() && (
            <button
              type="button"
              onClick={() => onSortChange && onSortChange('relevance')}
              className={`text-xs px-2.5 py-1 rounded border transition-colors ${
                sortBy === 'relevance'
                  ? 'border-accent text-accent bg-panel font-semibold'
                  : 'border-edge text-ink-secondary hover:text-ink bg-panel'
              }`}
            >
              Sort: Relevance
            </button>
          )}
          <Button
            size="xs"
            variant="outline"
            disabled={page <= 1 || isLoading}
            onClick={() => onPageChange && onPageChange(page - 1)}
            leftIcon={<ChevronLeft className="w-3.5 h-3.5" />}
          >
            Prev
          </Button>
          <span className="font-mono tabular-nums text-xs text-ink-secondary">
            Page {page} / {totalPages}
          </span>
          <Button
            size="xs"
            variant="outline"
            disabled={page >= totalPages || isLoading}
            onClick={() => onPageChange && onPageChange(page + 1)}
            rightIcon={<ChevronRight className="w-3.5 h-3.5" />}
          >
            Next
          </Button>
        </div>
      </div>
    </Card>
  );
}
