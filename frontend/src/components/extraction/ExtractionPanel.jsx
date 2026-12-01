import React, { useState } from 'react';
import {
  Layers,
  Sparkles,
  Copy,
  Check,
  Filter,
  CheckCheck,
} from 'lucide-react';
import { Card } from '../ui/Card';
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
    <Card className="p-0 overflow-hidden space-y-0 flex flex-col h-full">
      {/* Header Bar */}
      <div className="p-4 border-b border-slate-800 bg-surface-900 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Layers className="w-4 h-4 text-brand-400" />
            <h3 className="text-sm font-semibold text-white">Structured Entities & Review</h3>
            <DocumentTypeBadge documentType={normalizedType} size="xs" />
            <Badge variant="brand" size="xs">{fields.length} Fields</Badge>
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
          <p className="text-[11px] text-slate-400 mt-0.5">
            Document-type-specific extraction with provenance, validation, and HITL verification
          </p>
        </div>

        {/* Action Buttons & Mode Selector */}
        <div className="flex flex-wrap items-center gap-2">
          {onExtractionModeChange && (
            <div
              className="inline-flex items-center rounded-lg border border-slate-700/80 bg-surface-950 p-0.5 text-[11px]"
              role="group"
              aria-label="Extraction Mode"
            >
              <button
                type="button"
                disabled={!aiAvailable}
                title={aiAvailable ? 'Hybrid rule-based + AI recovery (Auto)' : aiDisabledTitle}
                onClick={() => onExtractionModeChange('hybrid')}
                className={`px-2 py-1 rounded-md font-medium transition-colors ${
                  extractionMode === 'hybrid' && aiAvailable
                    ? 'bg-brand-600 text-white'
                    : aiAvailable
                    ? 'text-slate-300 hover:text-white'
                    : 'text-slate-600 cursor-not-allowed'
                }`}
              >
                Hybrid (Auto)
              </button>
              <button
                type="button"
                title="Deterministic category extractors only"
                onClick={() => onExtractionModeChange('rule_based')}
                className={`px-2 py-1 rounded-md font-medium transition-colors ${
                  extractionMode === 'rule_based'
                    ? 'bg-slate-700 text-white'
                    : 'text-slate-300 hover:text-white'
                }`}
              >
                Rule-Based
              </button>
              <button
                type="button"
                disabled={!aiAvailable}
                title={aiAvailable ? 'AI-assisted schema extraction' : aiDisabledTitle}
                onClick={() => onExtractionModeChange('ai')}
                className={`px-2 py-1 rounded-md font-medium transition-colors ${
                  extractionMode === 'ai' && aiAvailable
                    ? 'bg-brand-600 text-white'
                    : aiAvailable
                    ? 'text-slate-300 hover:text-white'
                    : 'text-slate-600 cursor-not-allowed'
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
              leftIcon={<CheckCheck className="w-3.5 h-3.5 text-emerald-400" />}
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
              leftIcon={copiedAll ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
            >
              Copy JSON
            </Button>
          )}

          <Button
            size="xs"
            variant="primary"
            isLoading={isExtracting}
            onClick={() => onExtract && onExtract(extractionMode)}
            leftIcon={<Sparkles className="w-3.5 h-3.5" />}
          >
            {fields.length > 0 ? 'Re-extract Fields' : 'Extract Fields'}
          </Button>
        </div>
      </div>

      {/* Triage Filter Strip */}
      {fields.length > 0 && (
        <div className="p-2 px-4 border-b border-slate-800 bg-surface-950/70 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <Filter className="w-3.5 h-3.5 text-slate-400" />
            <button
              onClick={() => setFilterMode('all')}
              className={`px-2.5 py-1 rounded-md text-xs font-medium transition-all ${
                filterMode === 'all'
                  ? 'bg-brand-600 text-white'
                  : 'text-slate-400 hover:text-white hover:bg-surface-800'
              }`}
            >
              All ({fields.length})
            </button>
            <button
              onClick={() => setFilterMode('needs_review')}
              className={`px-2.5 py-1 rounded-md text-xs font-medium transition-all ${
                filterMode === 'needs_review'
                  ? 'bg-amber-600 text-white'
                  : 'text-amber-400 hover:bg-amber-500/10'
              }`}
            >
              Review Needed ({reviewCount})
            </button>
            <button
              onClick={() => setFilterMode('edited')}
              className={`px-2.5 py-1 rounded-md text-xs font-medium transition-all ${
                filterMode === 'edited'
                  ? 'bg-purple-600 text-white'
                  : 'text-purple-400 hover:bg-purple-500/10'
              }`}
            >
              Edited ({editedCount})
            </button>
            <button
              onClick={() => setFilterMode('validated')}
              className={`px-2.5 py-1 rounded-md text-xs font-medium transition-all ${
                filterMode === 'validated'
                  ? 'bg-emerald-600 text-white'
                  : 'text-emerald-400 hover:bg-emerald-500/10'
              }`}
            >
              Approved ({validatedCount})
            </button>
          </div>

          <span className="text-[11px] text-slate-400">
            Showing {filteredFields.length} of {fields.length} fields
          </span>
        </div>
      )}

      {/* Fields List Container */}
      <div className="p-4 space-y-5 overflow-y-auto max-h-[640px]">
        {fields.length === 0 ? (
          <div className="p-10 text-center space-y-3">
            <div className="w-12 h-12 rounded-2xl bg-surface-800 border border-slate-700 flex items-center justify-center mx-auto text-slate-400">
              <Layers className="w-6 h-6" />
            </div>
            <div className="space-y-1">
              <h4 className="text-sm font-semibold text-white">No structured fields extracted yet</h4>
              <p className="text-xs text-slate-400 max-w-sm mx-auto">
                Run specialized extraction to parse category-specific fields, tables, and validation checks.
              </p>
            </div>
            <Button
              size="sm"
              variant="primary"
              isLoading={isExtracting}
              onClick={() => onExtract && onExtract(extractionMode)}
              leftIcon={<Sparkles className="w-4 h-4" />}
            >
              Extract Structured Fields
            </Button>
          </div>
        ) : filteredFields.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400 space-y-1">
            <p className="font-semibold text-slate-300">No fields match the current filter</p>
            <p>Select "All" to inspect all extracted document entities.</p>
          </div>
        ) : (
          <>
            {baseSections.map((sec) => {
              const secFields = filteredFields.filter((f) => sec.keys.includes(f.field_name));
              if (secFields.length === 0) return null;

              return (
                <div key={sec.key} className="space-y-2.5">
                  <div className="flex items-center gap-2 border-b border-slate-800/80 pb-1">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                      {sec.title}
                    </span>
                    <span className="text-[10px] text-slate-400">({secFields.length})</span>
                  </div>
                  <div className="space-y-2">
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
              <div className="space-y-2.5">
                <div className="flex items-center gap-2 border-b border-slate-800/80 pb-1">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Additional Extracted Fields
                  </span>
                  <span className="text-[10px] text-slate-400">({extraFields.length})</span>
                </div>
                <div className="space-y-2">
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
    </Card>
  );
}
