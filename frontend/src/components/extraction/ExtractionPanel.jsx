import React, { useState } from 'react';
import {
  Layers,
  Copy,
  Check,
  Filter,
  CheckCheck,
} from 'lucide-react';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { ExtractionField } from './ExtractionField';
import { DocumentTypeBadge } from '../classification/DocumentTypeBadge';
import { documentsApi } from '../../services/api';
import { useToast } from '../../context/ToastContext';
import { extractApiErrorMessage } from '../../utils/errorMessage';

const CATEGORY_SECTION_MAP = {
  resume: [
    {
      key: 'contact',
      title: 'Personal & Contact Information',
      keys: ['full_name', 'email', 'phone', 'location', 'linkedin_url', 'github_url', 'professional_summary'],
    },
    {
      key: 'education',
      title: 'Education & Qualifications',
      keys: ['degree', 'institution', 'specialization', 'cgpa', 'percentage', 'graduation_year'],
    },
    {
      key: 'skills',
      title: 'Skills & Languages',
      keys: ['skills', 'languages'],
    },
    {
      key: 'experience',
      title: 'Work Experience & Projects',
      keys: ['work_experience', 'job_titles', 'employers', 'employment_dates', 'projects', 'dates'],
    },
    {
      key: 'certifications',
      title: 'Certifications',
      keys: ['certifications'],
    },
  ],
  invoice: [
    {
      key: 'invoice_info',
      title: 'Invoice Information',
      keys: ['invoice_number', 'invoice_date', 'due_date', 'payment_terms'],
    },
    {
      key: 'parties',
      title: 'Vendor & Customer Information',
      keys: ['vendor_name', 'vendor_address', 'vendor_tax_id', 'customer_name', 'customer_address', 'customer_tax_id'],
    },
    {
      key: 'financials',
      title: 'Financial Summary',
      keys: ['currency', 'subtotal', 'tax_amount', 'discount', 'total_amount'],
    },
    {
      key: 'line_items',
      title: 'Line Items',
      keys: ['line_items'],
    },
  ],
  receipt: [
    {
      key: 'merchant',
      title: 'Merchant & Receipt Information',
      keys: ['merchant_name', 'merchant_address', 'receipt_number', 'transaction_date', 'transaction_time', 'payment_method'],
    },
    {
      key: 'items',
      title: 'Purchased Items',
      keys: ['purchased_items'],
    },
    {
      key: 'totals',
      title: 'Payment Totals',
      keys: ['currency', 'tax_amount', 'discount', 'total_amount'],
    },
  ],
  identity_document: [
    {
      key: 'identity',
      title: 'Identity Details (Sensitive Identifiers Masked)',
      keys: ['identity_document_type', 'document_number', 'full_name', 'nationality'],
    },
    {
      key: 'validity',
      title: 'Validity & Issuing Authority',
      keys: ['date_of_birth', 'issue_date', 'expiry_date', 'issuing_authority'],
    },
  ],
  academic_certificate: [
    {
      key: 'student',
      title: 'Student Details',
      keys: ['student_name', 'certificate_number'],
    },
    {
      key: 'qualification',
      title: 'Institution & Qualification',
      keys: ['institution', 'qualification', 'specialization', 'awarding_authority', 'academic_year', 'graduation_year'],
    },
    {
      key: 'grades',
      title: 'Grades & Academic Scores',
      keys: ['grades', 'cgpa', 'percentage'],
    },
  ],
  bank_statement: [
    {
      key: 'account',
      title: 'Account Information (Masked)',
      keys: ['bank_name', 'account_holder', 'account_number', 'statement_period', 'currency'],
    },
    {
      key: 'summary',
      title: 'Statement Summary',
      keys: ['opening_balance', 'total_credits', 'total_debits', 'closing_balance'],
    },
    {
      key: 'transactions',
      title: 'Transaction Ledger',
      keys: ['transactions'],
    },
  ],
  legal_document: [
    {
      key: 'overview',
      title: 'Document Overview (Informational Only)',
      keys: ['legal_document_type', 'title', 'jurisdiction', 'contract_value'],
    },
    {
      key: 'parties_dates',
      title: 'Parties & Key Dates',
      keys: ['parties_involved', 'effective_date', 'execution_date', 'expiry_date', 'important_dates'],
    },
    {
      key: 'clauses',
      title: 'Clauses & Signatories',
      keys: ['clause_headings', 'signatories'],
    },
  ],
  unknown: [
    {
      key: 'general',
      title: 'General Extracted Information',
      keys: ['email', 'phone', 'linkedin_url', 'github_url', 'dates'],
    },
  ],
};

export function ExtractionPanel({
  fields = [],
  documentId,
  documentType = 'unknown',
  onExtract,
  onFieldUpdated,
  isExtracting = false,
  extractionMode = 'rule_based',
  onExtractionModeChange,
  aiStatus = null,
}) {
  const [copiedAll, setCopiedAll] = useState(false);
  const [filterMode, setFilterMode] = useState('all'); // 'all' | 'needs_review' | 'edited' | 'validated'
  const [isBulkApproving, setIsBulkApproving] = useState(false);
  const toast = useToast();

  const handleCopyJSON = () => {
    if (!fields || fields.length === 0) return;
    const jsonStr = JSON.stringify(fields, null, 2);
    navigator.clipboard.writeText(jsonStr);
    setCopiedAll(true);
    toast.success('Extracted fields JSON copied to clipboard.');
    setTimeout(() => setCopiedAll(false), 2000);
  };

  const handleBulkApprove = async () => {
    const unapproved = fields.filter((f) => f.needs_review && f.is_validated);
    if (unapproved.length === 0) {
      toast.info('No pending validated fields to approve.');
      return;
    }

    setIsBulkApproving(true);
    try {
      for (const field of unapproved) {
        await documentsApi.approveField(documentId, field.id);
      }
      toast.success(`Approved ${unapproved.length} validated fields.`);
      if (onFieldUpdated) onFieldUpdated();
    } catch (err) {
      toast.error(extractApiErrorMessage(err, 'Bulk approval encountered an error.'));
    } finally {
      setIsBulkApproving(false);
    }
  };

  const normalizedType = (documentType || 'unknown').toLowerCase();
  const baseSections = CATEGORY_SECTION_MAP[normalizedType] || CATEGORY_SECTION_MAP.unknown;
  const knownKeys = new Set(baseSections.flatMap((s) => s.keys));

  const reviewCount = fields.filter((f) => f.needs_review).length;
  const editedCount = fields.filter((f) => f.is_edited).length;
  const validatedCount = fields.filter((f) => f.is_validated && !f.needs_review).length;
  const aiAvailable = Boolean(aiStatus?.enabled && aiStatus?.provider_available);
  const aiDisabledTitle = !aiStatus?.enabled
    ? 'AI extraction is disabled on server configuration'
    : 'AI provider is unavailable or blocked by privacy policy';

  const filteredFields = fields.filter((f) => {
    if (filterMode === 'needs_review') return f.needs_review;
    if (filterMode === 'edited') return f.is_edited;
    if (filterMode === 'validated') return f.is_validated && !f.needs_review;
    return true;
  });

  const extraFields = filteredFields.filter((f) => !knownKeys.has(f.field_name));

  return (
    <section className="bg-panel border border-edge rounded-lg overflow-hidden flex flex-col">
      {/* Header Bar */}
      <div className="px-4 py-3 border-b border-edge bg-subtle flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Layers className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-ink">Structured Entities &amp; Review</h2>
            <DocumentTypeBadge documentType={normalizedType} size="xs" />
            <Badge variant="default" size="xs" className="font-mono tabular-nums">
              {fields.length} Fields
            </Badge>
            {reviewCount > 0 && (
              <Badge variant="warning" size="xs" dot>
                {reviewCount} Review Needed
              </Badge>
            )}
            {editedCount > 0 && (
              <Badge variant="purple" size="xs">
                {editedCount} Edited
              </Badge>
            )}
          </div>
          <p className="text-xs text-ink-muted mt-0.5">
            Category-typed extraction with provenance, validation checks, and human review
          </p>
        </div>

        {/* Action Buttons & Mode Selector */}
        <div className="flex flex-wrap items-center gap-2">
          {onExtractionModeChange && (
            <div
              className="inline-flex items-center rounded-md border border-edge-strong/70 bg-canvas p-0.5 text-[11px]"
              role="group"
              aria-label="Extraction Mode"
            >
              <button
                type="button"
                aria-pressed={extractionMode === 'hybrid' && aiAvailable}
                disabled={!aiAvailable}
                title={aiAvailable ? 'Hybrid rule-based + AI recovery (Auto)' : aiDisabledTitle}
                onClick={() => onExtractionModeChange('hybrid')}
                className={`px-2 py-1 rounded font-medium transition-colors ${
                  extractionMode === 'hybrid' && aiAvailable
                    ? 'bg-accent text-on-accent'
                    : aiAvailable
                      ? 'text-ink-secondary hover:text-ink'
                      : 'text-ink-muted opacity-45 cursor-not-allowed'
                }`}
              >
                Hybrid (Auto)
              </button>
              <button
                type="button"
                aria-pressed={extractionMode === 'rule_based'}
                title="Deterministic category extractors only"
                onClick={() => onExtractionModeChange('rule_based')}
                className={`px-2 py-1 rounded font-medium transition-colors ${
                  extractionMode === 'rule_based'
                    ? 'bg-panel text-ink border border-edge font-semibold'
                    : 'text-ink-secondary hover:text-ink'
                }`}
              >
                Rule-Based
              </button>
              <button
                type="button"
                aria-pressed={extractionMode === 'ai' && aiAvailable}
                disabled={!aiAvailable}
                title={aiAvailable ? 'AI-assisted schema extraction' : aiDisabledTitle}
                onClick={() => onExtractionModeChange('ai')}
                className={`px-2 py-1 rounded font-medium transition-colors ${
                  extractionMode === 'ai' && aiAvailable
                    ? 'bg-accent text-on-accent'
                    : aiAvailable
                      ? 'text-ink-secondary hover:text-ink'
                      : 'text-ink-muted opacity-45 cursor-not-allowed'
                }`}
              >
                AI
              </button>
            </div>
          )}

          {reviewCount > 0 && (
            <Button
              size="xs"
              variant="outline"
              isLoading={isBulkApproving}
              onClick={handleBulkApprove}
              leftIcon={<CheckCheck className="w-3.5 h-3.5 text-status-success" />}
              title="Approve all valid fields requiring review"
            >
              Approve Validated
            </Button>
          )}

          {fields.length > 0 && (
            <Button
              size="xs"
              variant="outline"
              onClick={handleCopyJSON}
              leftIcon={copiedAll ? <Check className="w-3.5 h-3.5 text-status-success" /> : <Copy className="w-3.5 h-3.5" />}
            >
              Copy JSON
            </Button>
          )}

          <Button
            size="xs"
            variant="primary"
            isLoading={isExtracting}
            onClick={() => onExtract && onExtract(extractionMode)}
            leftIcon={<Layers className="w-3.5 h-3.5" />}
          >
            {fields.length > 0 ? 'Re-extract Fields' : 'Extract Fields'}
          </Button>
        </div>
      </div>

      {/* Triage Filter Strip */}
      {fields.length > 0 && (
        <div className="px-4 py-2 border-b border-edge bg-canvas/70 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <Filter className="w-3.5 h-3.5 text-ink-muted" aria-hidden="true" />
            <button
              type="button"
              aria-pressed={filterMode === 'all'}
              onClick={() => setFilterMode('all')}
              className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                filterMode === 'all'
                  ? 'bg-accent text-on-accent'
                  : 'text-ink-secondary hover:text-ink hover:bg-hover'
              }`}
            >
              All ({fields.length})
            </button>
            <button
              type="button"
              aria-pressed={filterMode === 'needs_review'}
              onClick={() => setFilterMode('needs_review')}
              className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                filterMode === 'needs_review'
                  ? 'bg-status-warning-bg text-status-warning border border-status-warning/40 font-semibold'
                  : 'text-status-warning hover:bg-status-warning-bg/70'
              }`}
            >
              Review Needed ({reviewCount})
            </button>
            <button
              type="button"
              aria-pressed={filterMode === 'edited'}
              onClick={() => setFilterMode('edited')}
              className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                filterMode === 'edited'
                  ? 'bg-purple-500/15 text-purple-700 dark:text-purple-300 border border-purple-500/40 font-semibold'
                  : 'text-purple-700 dark:text-purple-300 hover:bg-purple-500/10'
              }`}
            >
              Edited ({editedCount})
            </button>
            <button
              type="button"
              aria-pressed={filterMode === 'validated'}
              onClick={() => setFilterMode('validated')}
              className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                filterMode === 'validated'
                  ? 'bg-status-success-bg text-status-success border border-status-success/40 font-semibold'
                  : 'text-status-success hover:bg-status-success-bg/70'
              }`}
            >
              Approved ({validatedCount})
            </button>
          </div>

          <span className="text-[11px] text-ink-muted font-mono tabular-nums">
            Showing {filteredFields.length} of {fields.length} fields
          </span>
        </div>
      )}

      {/* Fields List Container */}
      <div className="p-4 space-y-5">
        {fields.length === 0 ? (
          <div className="p-8 text-center space-y-3">
            <Layers className="w-6 h-6 text-ink-muted mx-auto" aria-hidden="true" />
            <div className="space-y-1">
              <h4 className="text-sm font-semibold text-ink">No structured fields extracted yet</h4>
              <p className="text-xs text-ink-muted max-w-sm mx-auto">
                Run extraction to parse category-specific fields, tables, and validation checks.
              </p>
            </div>
            <Button
              size="sm"
              variant="primary"
              isLoading={isExtracting}
              onClick={() => onExtract && onExtract(extractionMode)}
              leftIcon={<Layers className="w-4 h-4" />}
            >
              Extract Structured Fields
            </Button>
          </div>
        ) : filteredFields.length === 0 ? (
          <div className="p-8 text-center text-xs text-ink-muted space-y-1">
            <p className="font-semibold text-ink">No fields match the current filter</p>
            <p>Select &quot;All&quot; to inspect all extracted document entities.</p>
          </div>
        ) : (
          <>
            {baseSections.map((sec) => {
              const secFields = filteredFields.filter((f) => sec.keys.includes(f.field_name));
              if (secFields.length === 0) return null;

              return (
                <div key={sec.key} className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2 px-0.5">
                    <span className="text-xs font-semibold uppercase tracking-wider text-ink-muted">
                      {sec.title}
                    </span>
                    <span className="text-xs font-mono text-ink-muted tabular-nums">({secFields.length})</span>
                  </div>
                  <div className="border-t border-b border-edge divide-y divide-edge bg-panel">
                    {secFields.map((field) => (
                      <ExtractionField
                        key={field.id}
                        field={field}
                        documentId={documentId}
                        onFieldUpdated={onFieldUpdated}
                      />
                    ))}
                  </div>
                </div>
              );
            })}

            {extraFields.length > 0 && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2 px-0.5">
                  <span className="text-xs font-semibold uppercase tracking-wider text-ink-muted">
                    Additional Extracted Fields
                  </span>
                  <span className="text-xs font-mono text-ink-muted tabular-nums">({extraFields.length})</span>
                </div>
                <div className="border-t border-b border-edge divide-y divide-edge bg-panel">
                  {extraFields.map((field) => (
                    <ExtractionField
                      key={field.id}
                      field={field}
                      documentId={documentId}
                      onFieldUpdated={onFieldUpdated}
                    />
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </section>
  );
}
