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

  // Active filter chips for clear visibility & individual removal
  const activeChips = [];
  if (filters.document_type) {
    activeChips.push({ key: 'document_type', label: `Category: ${filters.document_type}` });
  }
  if (filters.status) {
    activeChips.push({ key: 'status', label: `Status: ${filters.status}` });
  }
  if (filters.workflow_status) {
    activeChips.push({ key: 'workflow_status', label: `Workflow: ${filters.workflow_status}` });
  }
  if (filters.assigned_queue) {
    activeChips.push({ key: 'assigned_queue', label: `Queue: ${filters.assigned_queue}` });
  }
  if (filters.job_status) {
    activeChips.push({ key: 'job_status', label: `Job: ${filters.job_status}` });
  }
  if (filters.file_format) {
    activeChips.push({ key: 'file_format', label: `Format: ${filters.file_format.toUpperCase()}` });
  }
  if (filters.extraction_method) {
    activeChips.push({ key: 'extraction_method', label: `Method: ${filters.extraction_method}` });
  }
  if (filters.review_filter) {
    activeChips.push({ key: 'review_filter', label: `Review: ${filters.review_filter.replace(/_/g, ' ')}` });
  }
  if (filters.confidence_min !== '' && filters.confidence_min !== undefined) {
    activeChips.push({ key: 'confidence_min', label: `Conf >= ${filters.confidence_min}` });
  }
  if (filters.confidence_max !== '' && filters.confidence_max !== undefined) {
    activeChips.push({ key: 'confidence_max', label: `Conf <= ${filters.confidence_max}` });
  }
  if (filters.date_from) {
    activeChips.push({ key: 'date_from', label: `From: ${filters.date_from}` });
  }
  if (filters.date_to) {
    activeChips.push({ key: 'date_to', label: `To: ${filters.date_to}` });
  }

  const renderSortIcon = (field) => {
    if (sortBy !== field) return <ArrowUpDown className="w-3 h-3 text-slate-500" />;
    return sortOrder === 'asc' ? (
      <ArrowUp className="w-3 h-3 text-brand-400" />
    ) : (
      <ArrowDown className="w-3 h-3 text-brand-400" />
    );
  };

  const hasAnyActiveFilter =
    Boolean(searchInput.trim()) || activeChips.length > 0 || filters.archived !== 'active';

  return (
    <Card className="p-0 overflow-hidden space-y-0">
      {/* Top Search & Repository Mode Bar */}
      <div className="p-4 border-b border-slate-800 bg-surface-900/95 space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          {/* Search Input + Scope */}
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 flex-1 max-w-2xl">
            <div className="relative flex-1">
              <Input
                placeholder="Search filenames, OCR text, fields (e.g. invoice_number:INV-2026-001)..."
                value={searchInput}
                onChange={(e) => onSearchInputChange && onSearchInputChange(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape' && onClearSearch) onClearSearch();
                }}
                aria-label="Search documents"
                leftIcon={<Search className="w-4 h-4 text-slate-400" />}
              />
              {searchInput && onClearSearch && (
                <button
                  type="button"
                  onClick={onClearSearch}
                  aria-label="Clear search"
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white p-1"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <select
              value={filters.search_scope || 'all'}
              onChange={(e) => onFilterChange && onFilterChange('search_scope', e.target.value)}
              aria-label="Search scope"
              className="bg-surface-950/90 border border-slate-800 rounded-lg px-2.5 py-2 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500"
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
            >
              <HelpCircle className="w-4 h-4 text-slate-400" />
            </Button>
          </div>

          {/* Archive Switch, Filter Toggle, Sort Selector & Refresh */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-slate-800 bg-surface-950 p-0.5 text-[11px]">
              {[
                { id: 'active', label: 'Active' },
                { id: 'archived', label: 'Archived' },
                { id: 'all', label: 'All' },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => onFilterChange && onFilterChange('archived', tab.id)}
                  className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                    (filters.archived || 'active') === tab.id
                      ? 'bg-brand-600 text-white'
                      : 'text-slate-400 hover:text-white'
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
                leftIcon={<Download className="w-3.5 h-3.5 text-brand-400" />}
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
                title="Refresh documents"
              >
                <RefreshCw className="w-3.5 h-3.5" />
              </Button>
            )}
          </div>
        </div>

        {/* Search Syntax Quick Hints */}
        {showSyntaxHelp && (
          <div className="p-2.5 rounded-xl bg-surface-950 border border-slate-800 text-[11px] text-slate-300 flex flex-wrap items-center gap-2">
            <span className="font-semibold text-brand-300">Search Syntax:</span>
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
                className="font-mono px-2 py-0.5 rounded bg-surface-900 border border-slate-700 hover:border-brand-500 text-slate-200 transition-colors"
              >
                {example}
              </button>
            ))}
          </div>
        )}

        {/* Collapsible Compact Advanced Filters */}
        {showFilters && (
          <div className="p-3 rounded-xl bg-surface-950/80 border border-slate-800 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
            <select
              value={filters.document_type || ''}
              onChange={(e) => onFilterChange('document_type', e.target.value)}
              aria-label="Filter by category"
              className="bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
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
              className="bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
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
              className="bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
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
              className="bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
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
              className="bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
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
              className="bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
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
              className="bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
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
              className="bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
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
                className="w-full bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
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
                className="w-full bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
              />
            </div>

            <div className="flex items-center gap-1.5 sm:col-span-2">
              <input
                type="date"
                value={filters.date_from || ''}
                onChange={(e) => onFilterChange('date_from', e.target.value)}
                aria-label="Upload date from"
                className="w-full bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
              />
              <span className="text-slate-500">to</span>
              <input
                type="date"
                value={filters.date_to || ''}
                onChange={(e) => onFilterChange('date_to', e.target.value)}
                aria-label="Upload date to"
                className="w-full bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200"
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
                    className="ml-1 hover:text-white"
                  >
                    <X className="w-3 h-3" />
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
                    className="ml-1 hover:text-white"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </Badge>
              ))}
              {hasAnyActiveFilter && onResetFilters && (
                <button
                  type="button"
                  onClick={onResetFilters}
                  className="text-[11px] text-slate-400 hover:text-white underline ml-1"
                >
                  Clear all
                </button>
              )}
            </div>
            <span className="text-[11px] font-mono text-slate-400">
              {total} matching result{total === 1 ? '' : 's'}
            </span>
          </div>
        )}
      </div>

      {/* Bulk Action Toolbar */}
      {selectedIds.length > 0 && (
        <div className="px-4 py-2.5 border-b border-brand-500/30 bg-brand-500/10 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs">
            <Badge variant="brand" size="xs">
              {selectedIds.length} selected
            </Badge>
            <span className="text-[11px] text-slate-300">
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
                leftIcon={<ArchiveRestore className="w-3 h-3 text-emerald-400" />}
              >
                Restore
              </Button>
            )}

            <Button
              size="xs"
              variant="outline"
              isLoading={isBulkLoading}
              onClick={() => onBulkAction && onBulkAction('delete')}
              leftIcon={<Trash2 className="w-3 h-3 text-rose-400" />}
            >
              Delete ({selectedIds.length})
            </Button>

            {onOpenExport && (
              <Button
                size="xs"
                variant="outline"
                onClick={() => onOpenExport('selected')}
                leftIcon={<Download className="w-3 h-3 text-brand-400" />}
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

      {/* Bulk Per-Document Outcome Summary */}
      {bulkSummary && (
        <div className="px-4 py-2.5 border-b border-slate-800 bg-surface-950/90 flex flex-col gap-1.5 text-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              {bulkSummary.failed_count === 0 ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-400" />
              ) : (
                <AlertCircle className="w-4 h-4 text-amber-400" />
              )}
              <span className="font-semibold text-white capitalize">
                Bulk {bulkSummary.action}: {bulkSummary.succeeded_count} succeeded, {bulkSummary.failed_count} failed
              </span>
            </div>
            {onDismissBulkSummary && (
              <button
                type="button"
                onClick={onDismissBulkSummary}
                aria-label="Dismiss bulk summary"
                className="text-slate-400 hover:text-white p-0.5"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
          {bulkSummary.failed_count > 0 && Array.isArray(bulkSummary.results) && (
            <div className="flex flex-wrap gap-2 pl-6 text-[11px] text-rose-300">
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

      {/* Table Container */}
      <div className="overflow-x-auto">
        {isLoading && documents.length === 0 ? (
          <div className="p-12 text-center text-slate-400 text-xs space-y-2">
            <RefreshCw className="w-6 h-6 animate-spin mx-auto text-brand-400" />
            <p>Loading matching documents...</p>
          </div>
        ) : documents.length === 0 ? (
          <div className="p-12 text-center space-y-3">
            <div className="w-12 h-12 rounded-2xl bg-surface-800 border border-slate-700 flex items-center justify-center mx-auto text-slate-400">
              <FileText className="w-6 h-6" />
            </div>
            <div className="space-y-1">
              <h4 className="text-sm font-semibold text-white">No documents found</h4>
              <p className="text-xs text-slate-400 max-w-sm mx-auto">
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
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-slate-800 bg-surface-950/60 text-slate-400 font-semibold uppercase tracking-wider text-[10px]">
                <th className="py-3 pl-4 pr-2 w-8">
                  <input
                    type="checkbox"
                    checked={allCurrentPageSelected}
                    onChange={() => onToggleSelectPage && onToggleSelectPage(currentPageIds)}
                    title="Select all documents on current page"
                    aria-label="Select all documents on current page"
                    className="rounded border-slate-700 bg-surface-950 text-brand-500 focus:ring-brand-500 cursor-pointer"
                  />
                </th>
                <th className="py-3 px-3">
                  <button
                    type="button"
                    onClick={() => onSortChange && onSortChange('filename')}
                    className="inline-flex items-center gap-1 hover:text-white uppercase"
                  >
                    Document File {renderSortIcon('filename')}
                  </button>
                </th>
                <th className="py-3 px-3">
                  <button
                    type="button"
                    onClick={() => onSortChange && onSortChange('classification_confidence')}
                    className="inline-flex items-center gap-1 hover:text-white uppercase"
                  >
                    Classification {renderSortIcon('classification_confidence')}
                  </button>
                </th>
                <th className="py-3 px-3">
                  <button
                    type="button"
                    onClick={() => onSortChange && onSortChange('file_size')}
                    className="inline-flex items-center gap-1 hover:text-white uppercase"
                  >
                    Size {renderSortIcon('file_size')}
                  </button>
                </th>
                <th className="py-3 px-3">
                  <button
                    type="button"
                    onClick={() => onSortChange && onSortChange('status')}
                    className="inline-flex items-center gap-1 hover:text-white uppercase"
                  >
                    Status & Workflow {renderSortIcon('status')}
                  </button>
                </th>
                <th className="py-3 px-3">
                  <button
                    type="button"
                    onClick={() => onSortChange && onSortChange('created_at')}
                    className="inline-flex items-center gap-1 hover:text-white uppercase"
                  >
                    Date Ingested {renderSortIcon('created_at')}
                  </button>
                </th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {documents.map((doc) => (
                <DocumentRow
                  key={doc.id}
                  document={doc}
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
        )}
      </div>

      {/* Server-Side Pagination Footer */}
      <div className="p-3 border-t border-slate-800 bg-surface-950/40 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-slate-400 px-4">
        <div className="flex items-center gap-3">
          <span>
            Showing <strong className="text-slate-200">{startIdx}-{endIdx}</strong> of{' '}
            <strong className="text-slate-200">{total}</strong> documents
          </span>
          <select
            value={limit}
            onChange={(e) => onLimitChange && onLimitChange(Number(e.target.value))}
            aria-label="Rows per page"
            className="bg-surface-900 border border-slate-800 rounded px-2 py-1 text-[11px] text-slate-200"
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
              className={`text-[11px] px-2 py-1 rounded border ${
                sortBy === 'relevance'
                  ? 'border-brand-500/50 text-brand-300 bg-brand-500/10'
                  : 'border-slate-800 text-slate-400 hover:text-white'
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
          <span className="font-mono text-[11px] text-slate-300">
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
