import React, { useState, useEffect } from 'react';
import {
  Download,
  FileSpreadsheet,
  FileJson,
  FileText,
  ShieldCheck,
  AlertTriangle,
} from 'lucide-react';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { DOCUMENT_CATEGORIES } from '../classification/DocumentTypeBadge';
import { exportsApi } from '../../services/api';
import { useToast } from '../../context/ToastContext';

const FORMAT_OPTIONS = [
  { id: 'xlsx', label: 'Excel (.xlsx)', icon: FileSpreadsheet, hint: 'Multi-sheet workbook' },
  { id: 'json', label: 'JSON (.json)', icon: FileJson, hint: 'Nested structured schema' },
  { id: 'csv', label: 'CSV (.csv)', icon: FileText, hint: 'Normalized flat records' },
];

export function ExportDialog({
  isOpen,
  onClose,
  initialScope = 'selected',
  documentId = null,
  documentName = null,
  selectedIds = [],
  activeFilters = null,
  matchingCount = 0,
  defaultCategory = '',
  availableFields = [],
  hasUnreviewedWarning = false,
  reprocessReviewRequired = false,
}) {
  const [format, setFormat] = useState('xlsx');
  const [scope, setScope] = useState(initialScope);
  const [category, setCategory] = useState(defaultCategory || '');
  const [approvedOnly, setApprovedOnly] = useState(false);
  const [completedWorkflowsOnly, setCompletedWorkflowsOnly] = useState(false);
  const [validatedFieldsOnly, setValidatedFieldsOnly] = useState(false);
  const [excludeFieldsNeedingReview, setExcludeFieldsNeedingReview] = useState(false);
  const [includeConfidence, setIncludeConfidence] = useState(true);
  const [includeWorkflow, setIncludeWorkflow] = useState(true);
  const [includeEvidence, setIncludeEvidence] = useState(false);
  const [includeArchived, setIncludeArchived] = useState(false);
  const [selectedFieldsText, setSelectedFieldsText] = useState('');
  const [capabilities, setCapabilities] = useState(null);
  const [isExporting, setIsExporting] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);

  const toast = useToast();

  useEffect(() => {
    if (!isOpen) return;
    setScope(initialScope);
    setCategory(defaultCategory || '');
    setErrorMsg(null);
    exportsApi
      .getCapabilities()
      .then((cap) => setCapabilities(cap))
      .catch(() => {});
  }, [isOpen, initialScope, defaultCategory]);

  const parseErrorBlob = async (err) => {
    const data = err?.response?.data;
    if (data instanceof Blob) {
      try {
        const txt = await data.text();
        const parsed = JSON.parse(txt);
        return (
          parsed?.error?.message ||
          parsed?.message ||
          parsed?.detail ||
          'Structured export failed.'
        );
      } catch {
        return err.message || 'Structured export failed.';
      }
    }
    return data?.error?.message || data?.message || err.message || 'Structured export failed.';
  };

  const handleDownload = async () => {
    if (isExporting) return;
    if (scope === 'category' && !category) {
      setErrorMsg('Please select a document category to export.');
      return;
    }

    setErrorMsg(null);
    setIsExporting(true);

    try {
      const cleanedFields = selectedFieldsText
        .split(',')
        .map((s) => s.trim().toLowerCase())
        .filter(Boolean);

      const options = {
        approved_only: approvedOnly,
        completed_workflows_only: completedWorkflowsOnly,
        validated_fields_only: validatedFieldsOnly,
        exclude_fields_needing_review: excludeFieldsNeedingReview,
        include_confidence: includeConfidence,
        include_evidence: includeEvidence,
        include_workflow: includeWorkflow,
        include_archived: includeArchived,
        ...(cleanedFields.length > 0 ? { selected_fields: cleanedFields } : {}),
      };

      const payload = { format, scope, options };
      if (scope === 'single') {
        payload.document_id = documentId;
      } else if (scope === 'selected') {
        payload.document_ids = selectedIds;
      } else if (scope === 'category') {
        payload.category = category;
      } else if (scope === 'filtered') {
        payload.filters = activeFilters || {};
      }

      const result = await exportsApi.createAndDownload(payload);
      const url = window.URL.createObjectURL(result.blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = result.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);

      if (result.exportedDocuments === 0) {
        toast.warning(
          `Downloaded ${result.filename}, but 0 documents matched your review/inclusion filters (${result.omittedCount} skipped).`
        );
      } else {
        const omitNote = result.omittedCount > 0 ? ` (${result.omittedCount} skipped)` : '';
        toast.success(
          `Exported ${result.exportedDocuments} doc(s), ${result.exportedRecords} record(s) to ${result.filename}${omitNote}.`
        );
      }
      onClose();
    } catch (err) {
      const msg = await parseErrorBlob(err);
      setErrorMsg(msg);
      toast.error(msg);
    } finally {
      setIsExporting(false);
    }
  };

  const scopeSummaryText = () => {
    if (scope === 'single') return `Document #${documentId}${documentName ? ` (${documentName})` : ''}`;
    if (scope === 'selected') return `${selectedIds.length} checked document(s)`;
    if (scope === 'filtered') return `All ${matchingCount} matching filtered document(s) across repository`;
    if (scope === 'category') return `All documents in category: ${category || '(select category)'}`;
    return scope;
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={isExporting ? () => {} : onClose}
      title="Export Structured Document Data"
      description="Export normalized extracted fields and nested records in CSV, JSON, or Excel (.xlsx)."
      maxWidth="max-w-xl"
    >
      <div className="space-y-4 text-xs">
        {/* Privacy Guarantee Banner */}
        <div className="p-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex items-start gap-2 text-emerald-200">
          <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
          <span>
            Protected identity numbers and bank account identifiers remain masked. Raw OCR text, internal paths, and AI keys are excluded automatically.
          </span>
        </div>

        {/* Review / Quality Warning Banner */}
        {(hasUnreviewedWarning || reprocessReviewRequired) && (
          <div className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-start gap-2 text-amber-200">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
            <span>
              {reprocessReviewRequired
                ? 'This document was reprocessed after prior approval and requires re-review. Quality warnings will be embedded in the export.'
                : 'Selected content includes unreviewed or low-confidence extracted fields unless filtered below.'}
            </span>
          </div>
        )}

        {/* Format Selection */}
        <div className="space-y-1.5">
          <label className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Export Format
          </label>
          <div className="grid grid-cols-3 gap-2">
            {FORMAT_OPTIONS.map((opt) => {
              const Icon = opt.icon;
              const active = format === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setFormat(opt.id)}
                  className={`p-2.5 rounded-xl border text-left transition-all ${
                    active
                      ? 'bg-brand-500/15 border-brand-500 text-white'
                      : 'bg-surface-950/70 border-slate-800 text-slate-300 hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-semibold">
                    <Icon className={`w-4 h-4 ${active ? 'text-brand-400' : 'text-slate-400'}`} />
                    <span>{opt.label}</span>
                  </div>
                  <p className="text-[10px] text-slate-400 mt-1">{opt.hint}</p>
                </button>
              );
            })}
          </div>
        </div>

        {/* Scope Summary / Switcher (for repository views) */}
        <div className="p-3 rounded-xl bg-surface-950/80 border border-slate-800 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Export Scope
            </span>
            {capabilities && (
              <Badge variant="default" size="xs">
                Max {capabilities.max_documents} docs / {capabilities.max_records} records
              </Badge>
            )}
          </div>

          {initialScope !== 'single' && (
            <div className="flex flex-wrap gap-1.5">
              {selectedIds.length > 0 && (
                <Button
                  size="xs"
                  variant={scope === 'selected' ? 'primary' : 'outline'}
                  onClick={() => setScope('selected')}
                >
                  Selected ({selectedIds.length})
                </Button>
              )}
              <Button
                size="xs"
                variant={scope === 'filtered' ? 'primary' : 'outline'}
                onClick={() => setScope('filtered')}
              >
                All Matching ({matchingCount})
              </Button>
              <Button
                size="xs"
                variant={scope === 'category' ? 'primary' : 'outline'}
                onClick={() => setScope('category')}
              >
                By Category
              </Button>
            </div>
          )}

          {scope === 'category' && (
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              aria-label="Export document category"
              className="w-full bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-200 mt-1"
            >
              <option value="">Select Category...</option>
              {DOCUMENT_CATEGORIES.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
          )}

          <p className="text-[11px] text-slate-300 font-mono">
            Target: <strong className="text-white">{scopeSummaryText()}</strong>
          </p>
        </div>

        {/* Review & Quality Controls */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-slate-200">
          <label className="flex items-center gap-2 p-2 rounded-lg bg-surface-950/50 border border-slate-800/80 cursor-pointer">
            <input type="checkbox" checked={approvedOnly} onChange={(e) => setApprovedOnly(e.target.checked)} />
            <span>Human-approved docs only</span>
          </label>
          <label className="flex items-center gap-2 p-2 rounded-lg bg-surface-950/50 border border-slate-800/80 cursor-pointer">
            <input
              type="checkbox"
              checked={completedWorkflowsOnly}
              onChange={(e) => setCompletedWorkflowsOnly(e.target.checked)}
            />
            <span>Completed workflows only</span>
          </label>
          <label className="flex items-center gap-2 p-2 rounded-lg bg-surface-950/50 border border-slate-800/80 cursor-pointer">
            <input type="checkbox" checked={validatedFieldsOnly} onChange={(e) => setValidatedFieldsOnly(e.target.checked)} />
            <span>Validated fields only</span>
          </label>
          <label className="flex items-center gap-2 p-2 rounded-lg bg-surface-950/50 border border-slate-800/80 cursor-pointer">
            <input
              type="checkbox"
              checked={excludeFieldsNeedingReview}
              onChange={(e) => setExcludeFieldsNeedingReview(e.target.checked)}
            />
            <span>Exclude fields needing review</span>
          </label>
          <label className="flex items-center gap-2 p-2 rounded-lg bg-surface-950/50 border border-slate-800/80 cursor-pointer">
            <input type="checkbox" checked={includeConfidence} onChange={(e) => setIncludeConfidence(e.target.checked)} />
            <span>Include confidence scores</span>
          </label>
          <label className="flex items-center gap-2 p-2 rounded-lg bg-surface-950/50 border border-slate-800/80 cursor-pointer">
            <input type="checkbox" checked={includeWorkflow} onChange={(e) => setIncludeWorkflow(e.target.checked)} />
            <span>Include workflow metadata</span>
          </label>
          <label className="flex items-center gap-2 p-2 rounded-lg bg-surface-950/50 border border-slate-800/80 cursor-pointer">
            <input type="checkbox" checked={includeEvidence} onChange={(e) => setIncludeEvidence(e.target.checked)} />
            <span>Include sanitized evidence</span>
          </label>
          <label className="flex items-center gap-2 p-2 rounded-lg bg-surface-950/50 border border-slate-800/80 cursor-pointer">
            <input type="checkbox" checked={includeArchived} onChange={(e) => setIncludeArchived(e.target.checked)} />
            <span>Include archived documents</span>
          </label>
        </div>

        {/* Optional Field Subset Filter */}
        <div className="space-y-1">
          <label className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Optional Field Subset (comma-separated)
          </label>
          <input
            type="text"
            value={selectedFieldsText}
            onChange={(e) => setSelectedFieldsText(e.target.value)}
            placeholder={
              availableFields.length > 0
                ? `All extracted fields (e.g. ${availableFields.slice(0, 3).join(', ')})`
                : 'Leave blank to export all eligible fields (e.g. invoice_number, total_amount)'
            }
            className="w-full bg-surface-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500"
          />
        </div>

        {errorMsg && (
          <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-[11px]">
            {errorMsg}
          </div>
        )}

        <div className="flex justify-end gap-2 pt-1">
          <Button type="button" size="sm" variant="ghost" disabled={isExporting} onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="button"
            size="sm"
            variant="primary"
            isLoading={isExporting}
            onClick={handleDownload}
            leftIcon={<Download className="w-4 h-4" />}
          >
            Download {format.toUpperCase()}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
