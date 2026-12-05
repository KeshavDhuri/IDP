import React, { useState, useEffect } from 'react';
import {
  Copy,
  Check,
  Edit2,
  X,
  ChevronDown,
  ChevronUp,
  ShieldCheck,
  Lock,
} from 'lucide-react';
import { ConfidenceIndicator } from './ConfidenceIndicator';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { documentsApi } from '../../services/api';
import { useToast } from '../../context/ToastContext';
import { extractApiErrorMessage } from '../../utils/errorMessage';

export function ExtractionField({ field, documentId, onFieldUpdated }) {
  const isStructured = Array.isArray(field.structured_value) && field.structured_value.length > 0;
  const [isEditing, setIsEditing] = useState(false);
  const [editValue, setEditValue] = useState(
    isStructured
      ? JSON.stringify(field.structured_value, null, 2)
      : field.field_value || ''
  );
  const [isSaving, setIsSaving] = useState(false);
  const [isApproving, setIsApproving] = useState(false);
  const [copied, setCopied] = useState(false);
  const [showDetails, setShowDetails] = useState(false);

  const toast = useToast();

  useEffect(() => {
    if (!isEditing) {
      setEditValue(
        isStructured
          ? JSON.stringify(field.structured_value, null, 2)
          : field.field_value || ''
      );
    }
  }, [field.field_value, field.structured_value, isStructured, isEditing]);

  const handleCopy = (e) => {
    e.stopPropagation();
    const copyText = isStructured
      ? JSON.stringify(field.structured_value, null, 2)
      : field.field_value;
    if (!copyText) return;
    navigator.clipboard.writeText(copyText);
    setCopied(true);
    toast.success(`Copied ${field.field_name}`);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleSaveEdit = async () => {
    if (!editValue.trim()) {
      toast.error('Field value cannot be empty.');
      return;
    }

    setIsSaving(true);
    try {
      let updated;
      if (isStructured) {
        let parsedJson;
        try {
          parsedJson = JSON.parse(editValue);
        } catch (parseErr) {
          toast.error('Structured record edit must be valid JSON.');
          setIsSaving(false);
          return;
        }
        updated = await documentsApi.updateField(documentId, field.id, null, parsedJson);
      } else {
        updated = await documentsApi.updateField(documentId, field.id, editValue);
      }
      toast.success(`Updated "${field.field_name}" successfully.`);
      setIsEditing(false);
      if (onFieldUpdated) onFieldUpdated(updated);
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Failed to update field.');
      toast.error(msg);
    } finally {
      setIsSaving(false);
    }
  };

  const handleApprove = async () => {
    setIsApproving(true);
    try {
      const approved = await documentsApi.approveField(documentId, field.id);
      toast.success(`Approved "${field.field_name}".`);
      if (onFieldUpdated) onFieldUpdated(approved);
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Failed to approve field.');
      toast.error(msg);
    } finally {
      setIsApproving(false);
    }
  };

  const formatFieldName = (name) => {
    if (!name) return '';
    return name
      .replace(/_/g, ' ')
      .replace(/\b\w/g, (l) => l.toUpperCase());
  };

  const humanFieldLabel = formatFieldName(field.field_name);

  const getMethodIndicator = () => {
    if (field.is_edited) {
      return { label: 'Human Edited', variant: 'purple' };
    }
    if (field.validation_message === 'Approved by reviewer') {
      return { label: 'Human Approved', variant: 'success' };
    }
    const method = (field.extraction_method || '').toLowerCase();
    if (method === 'hybrid_verified') {
      return { label: 'Hybrid Verified', variant: 'brand' };
    }
    if (method === 'hybrid_conflict') {
      return { label: 'Conflict Detected', variant: 'warning' };
    }
    if (method.startsWith('ai_')) {
      return { label: 'AI-Assisted', variant: 'info' };
    }
    return { label: 'Rule-Based', variant: 'default' };
  };

  const methodBadge = getMethodIndicator();

  const renderStructuredPreview = () => {
    if (!isStructured) {
      return (
        <p className="text-sm font-medium text-ink break-words">
          {field.field_value || <span className="text-ink-muted italic font-normal">No value</span>}
        </p>
      );
    }

    const firstItem = field.structured_value[0];
    if (firstItem && typeof firstItem === 'object' && !Array.isArray(firstItem)) {
      const columns = Object.keys(firstItem);
      return (
        <div className="overflow-x-auto border border-edge rounded-md mt-1.5">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="bg-subtle border-b border-edge text-ink-muted uppercase text-[11px] tracking-wider">
                {columns.map((col) => (
                  <th key={col} className="py-2 px-2.5 font-semibold whitespace-nowrap">
                    {formatFieldName(col)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-edge">
              {field.structured_value.map((row, rIdx) => (
                <tr key={rIdx} className="bg-panel">
                  {columns.map((col) => {
                    const cellVal = row[col];
                    return (
                      <td key={col} className="py-2 px-2.5 text-ink font-mono text-[11px] tabular-nums align-top">
                        {Array.isArray(cellVal)
                          ? cellVal.join('; ')
                          : cellVal !== null && cellVal !== undefined
                            ? String(cellVal)
                            : '—'}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }

    return (
      <div className="flex flex-wrap gap-1.5 mt-1.5">
        {field.structured_value.map((item, idx) => (
          <span
            key={idx}
            className="text-xs px-2 py-0.5 rounded-md bg-subtle border border-edge text-ink"
          >
            {String(item)}
          </span>
        ))}
      </div>
    );
  };

  return (
    <div
      className={`p-3.5 transition-colors ${
        field.needs_review
          ? 'bg-status-warning-bg/40 border-l-2 border-l-status-warning'
          : field.is_edited
            ? 'bg-panel border-l-2 border-l-purple-500'
            : 'bg-panel hover:bg-subtle/50'
      }`}
    >
      {/* Top Header: Field Name & Status Indicators */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-1.5">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <span className="text-xs font-semibold text-ink tracking-tight">
            {humanFieldLabel}
          </span>
          <span className="text-[11px] font-mono text-ink-muted">({field.field_name})</span>
          {field.is_sensitive && (
            <Badge variant="default" size="xs" title="Sensitive identifier masked">
              <Lock className="w-3 h-3" aria-hidden="true" />
              <span>Masked</span>
            </Badge>
          )}
        </div>

        <div className="flex items-center gap-1.5 shrink-0 flex-wrap justify-end">
          <Badge variant={methodBadge.variant} size="xs" title={`Source: ${field.extraction_method || 'rule_based'}`}>
            {methodBadge.label}
          </Badge>

          {field.needs_review && (
            <Badge variant="warning" size="xs" dot>
              Review Needed
            </Badge>
          )}

          {field.is_validated ? (
            <Badge variant="success" size="xs">
              Validated
            </Badge>
          ) : (
            <Badge variant="danger" size="xs">
              Unvalidated
            </Badge>
          )}

          <ConfidenceIndicator score={field.confidence_score} />
        </div>
      </div>

      {/* Field Value Display OR Edit Mode */}
      {isEditing ? (
        <div className="pt-2 space-y-2">
          <div className="flex items-start gap-2">
            {isStructured ? (
              <textarea
                rows={5}
                aria-label={`Edit ${humanFieldLabel} JSON`}
                value={editValue}
                onChange={(e) => setEditValue(e.target.value)}
                className="flex-1 bg-canvas border border-accent-secondary rounded-md px-3 py-1.5 text-xs text-ink focus:outline-none focus:ring-2 focus:ring-accent-secondary font-mono"
                autoFocus
              />
            ) : (
              <input
                type="text"
                aria-label={`Edit ${humanFieldLabel}`}
                value={editValue}
                onChange={(e) => setEditValue(e.target.value)}
                className="flex-1 bg-canvas border border-accent-secondary rounded-md px-3 py-1.5 text-xs text-ink focus:outline-none focus:ring-2 focus:ring-accent-secondary font-medium"
                autoFocus
                onKeyDown={(e) => {
                  if (e.key === 'Enter') handleSaveEdit();
                  if (e.key === 'Escape') setIsEditing(false);
                }}
              />
            )}
            <Button
              size="xs"
              variant="success"
              isLoading={isSaving}
              onClick={handleSaveEdit}
              aria-label={`Save ${humanFieldLabel}`}
              title="Save corrections"
            >
              <Check className="w-3.5 h-3.5" />
            </Button>
            <Button
              size="xs"
              variant="outline"
              onClick={() => {
                setEditValue(
                  isStructured
                    ? JSON.stringify(field.structured_value, null, 2)
                    : field.field_value || ''
                );
                setIsEditing(false);
              }}
              aria-label={`Cancel editing ${humanFieldLabel}`}
              title="Cancel"
            >
              <X className="w-3.5 h-3.5" />
            </Button>
          </div>
          <p className="text-[11px] text-ink-muted">
            {isStructured ? 'Edit valid JSON array/object and save.' : 'Press Enter to save or Escape to cancel.'}
          </p>
        </div>
      ) : (
        <div
          className={`flex gap-2.5 pt-1 ${
            isStructured ? 'flex-col' : 'items-start justify-between'
          }`}
        >
          <div className={isStructured ? 'w-full min-w-0 order-2' : 'flex-1 min-w-0'}>
            {renderStructuredPreview()}
          </div>

          {/* Action Icons Strip */}
          <div
            className={`flex items-center gap-1 shrink-0 ${
              isStructured ? 'justify-end order-1 border-b border-edge/60 pb-1.5' : ''
            }`}
          >
            {field.needs_review && (
              <Button
                size="xs"
                variant="outline"
                isLoading={isApproving}
                onClick={handleApprove}
                leftIcon={<ShieldCheck className="w-3.5 h-3.5 text-status-success" />}
                title="Approve field"
              >
                Approve
              </Button>
            )}

            <button
              type="button"
              onClick={() => setIsEditing(true)}
              aria-label={`Edit ${humanFieldLabel}`}
              title="Edit value"
              className="p-1.5 min-w-[30px] min-h-[30px] inline-flex items-center justify-center text-ink-muted hover:text-ink rounded-md hover:bg-hover transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary"
            >
              <Edit2 className="w-3.5 h-3.5" aria-hidden="true" />
            </button>

            <button
              type="button"
              onClick={handleCopy}
              aria-label={`Copy ${humanFieldLabel}`}
              title="Copy value"
              className="p-1.5 min-w-[30px] min-h-[30px] inline-flex items-center justify-center text-ink-muted hover:text-ink rounded-md hover:bg-hover transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary"
            >
              {copied ? (
                <Check className="w-3.5 h-3.5 text-status-success" aria-hidden="true" />
              ) : (
                <Copy className="w-3.5 h-3.5" aria-hidden="true" />
              )}
            </button>

            <button
              type="button"
              onClick={() => setShowDetails(!showDetails)}
              aria-label={`Toggle provenance for ${humanFieldLabel}`}
              aria-expanded={showDetails}
              title="Toggle provenance details"
              className="p-1.5 min-w-[30px] min-h-[30px] inline-flex items-center justify-center text-ink-muted hover:text-ink rounded-md hover:bg-hover transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary"
            >
              {showDetails ? (
                <ChevronUp className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
              )}
            </button>
          </div>
        </div>
      )}

      {!isEditing &&
        (field.extraction_method === 'hybrid_conflict' || (!field.is_validated && field.validation_message)) && (
          <p className="mt-2 text-[11px] text-status-warning bg-status-warning-bg border border-status-warning/30 rounded-md px-2.5 py-1">
            {field.validation_message}
          </p>
        )}

      {/* Expanded Provenance & Diagnosis Details */}
      {showDetails && (
        <div className="mt-3 pt-3 border-t border-edge space-y-2 text-xs">
          <div className="flex flex-wrap items-center gap-4 text-[11px] font-mono text-ink-muted">
            <span>
              Method: <strong className="text-ink">{field.extraction_method || 'rule_based'}</strong>
            </span>
            <span>
              Source Page:{' '}
              <strong className="text-ink">
                {field.source_page !== null && field.source_page !== undefined
                  ? `Page ${field.source_page}`
                  : 'Page unavailable'}
              </strong>
            </span>
          </div>

          {(field.source_snippet || field.original_value) && (
            <div className="space-y-1">
              <div className="flex items-center justify-between">
                <span className="text-[11px] uppercase font-mono text-ink-muted">
                  Source Evidence Snippet
                </span>
                {field.is_edited && (
                  <span className="text-[11px] text-purple-600 dark:text-purple-300 font-medium">
                    Preserved Evidence
                  </span>
                )}
              </div>
              <p className="p-2 bg-subtle border border-edge rounded-md text-ink-secondary font-mono text-[11px] whitespace-pre-wrap max-h-28 overflow-y-auto break-words">
                {field.source_snippet || field.original_value}
              </p>
            </div>
          )}

          {field.validation_message && (
            <div className="flex items-start gap-1.5 text-[11px] text-ink-muted bg-subtle p-2 rounded-md border border-edge">
              <span className="font-semibold text-ink shrink-0">Diagnosis:</span>
              <span className={field.is_validated ? 'text-ink-secondary' : 'text-status-warning'}>
                {field.validation_message}
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
