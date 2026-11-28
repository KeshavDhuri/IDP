import React, { useState } from 'react';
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
      const msg =
        err.response?.data?.error?.message ||
        err.response?.data?.message ||
        err.message ||
        'Failed to update field.';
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
      const msg = err.response?.data?.message || err.message || 'Failed to approve field.';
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
      return { label: 'AI-Assisted', variant: 'brand' };
    }
    return { label: 'Rule-Based', variant: 'default' };
  };

  const methodBadge = getMethodIndicator();

  const renderStructuredPreview = () => {
    if (!isStructured) {
      return (
        <p className="text-sm font-medium text-white break-words">
          {field.field_value || <span className="text-slate-400 italic">No value</span>}
        </p>
      );
    }

    const firstItem = field.structured_value[0];
    if (firstItem && typeof firstItem === 'object' && !Array.isArray(firstItem)) {
      const columns = Object.keys(firstItem);
      return (
        <div className="overflow-x-auto border border-slate-800 rounded-lg mt-1">
          <table className="w-full text-left text-[11px] border-collapse">
            <thead>
              <tr className="bg-surface-900 border-b border-slate-800 text-slate-400 uppercase text-[10px]">
                {columns.map((col) => (
                  <th key={col} className="py-2 px-2.5 font-semibold">
                    {formatFieldName(col)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {field.structured_value.map((row, rIdx) => (
                <tr key={rIdx} className="bg-surface-950/40">
                  {columns.map((col) => {
                    const cellVal = row[col];
                    return (
                      <td key={col} className="py-2 px-2.5 text-slate-200 font-mono align-top">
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
      <div className="flex flex-wrap gap-1.5 mt-1">
        {field.structured_value.map((item, idx) => (
          <span
            key={idx}
            className="text-xs px-2 py-0.5 rounded-md bg-surface-900 border border-slate-700/80 text-slate-200"
          >
            {String(item)}
          </span>
        ))}
      </div>
    );
  };

  return (
    <div
      className={`p-3.5 sm:p-4 rounded-xl border transition-all ${
        field.needs_review
          ? 'bg-amber-500/5 border-amber-500/30'
          : field.is_edited
          ? 'bg-purple-500/5 border-purple-500/30'
          : 'bg-surface-950/60 border-slate-800/80 hover:border-slate-700/80'
      }`}
    >
      {/* Top Header: Field Name & Badges */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-bold text-slate-200 tracking-tight">
            {formatFieldName(field.field_name)}
          </span>
          <span className="text-[10px] font-mono text-slate-400">({field.field_name})</span>
          {field.is_sensitive && (
            <Badge variant="default" size="xs" title="Sensitive identifier masked">
              <Lock className="w-2.5 h-2.5" />
              Masked
            </Badge>
          )}
        </div>

        <div className="flex items-center gap-1.5 shrink-0 flex-wrap justify-end">
          <Badge variant={methodBadge.variant} size="xs" title={`Source: ${field.extraction_method || 'rule_based'}`}>
            {methodBadge.label}
          </Badge>

          {field.is_edited && (
            <Badge variant="purple" size="xs">
              Edited
            </Badge>
          )}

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
                value={editValue}
                onChange={(e) => setEditValue(e.target.value)}
                className="flex-1 bg-surface-900 border border-brand-500 rounded-lg px-3 py-1.5 text-xs text-white focus:outline-none focus:ring-1 focus:ring-brand-500 font-mono"
                autoFocus
              />
            ) : (
              <input
                type="text"
                value={editValue}
                onChange={(e) => setEditValue(e.target.value)}
                className="flex-1 bg-surface-900 border border-brand-500 rounded-lg px-3 py-1.5 text-xs text-white focus:outline-none focus:ring-1 focus:ring-brand-500 font-medium"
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
              title="Cancel"
            >
              <X className="w-3.5 h-3.5" />
            </Button>
          </div>
          <p className="text-[10px] text-slate-400">
            {isStructured ? 'Edit valid JSON array/object and save.' : 'Press Enter to save or Escape to cancel.'}
          </p>
        </div>
      ) : (
        <div className="flex items-start justify-between gap-3 pt-1">
          <div className="flex-1 min-w-0">{renderStructuredPreview()}</div>

          {/* Action Icons Strip */}
          <div className="flex items-center gap-1 shrink-0">
            {field.needs_review && (
              <Button
                size="xs"
                variant="outline"
                isLoading={isApproving}
                onClick={handleApprove}
                leftIcon={<ShieldCheck className="w-3 h-3 text-emerald-400" />}
                title="Approve field"
              >
                Approve
              </Button>
            )}

            <button
              onClick={() => setIsEditing(true)}
              title="Edit value"
              className="p-1.5 text-slate-400 hover:text-white rounded-lg hover:bg-surface-800 transition-colors"
            >
              <Edit2 className="w-3.5 h-3.5" />
            </button>

            <button
              onClick={handleCopy}
              title="Copy value"
              className="p-1.5 text-slate-400 hover:text-white rounded-lg hover:bg-surface-800 transition-colors"
            >
              {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
            </button>

            <button
              onClick={() => setShowDetails(!showDetails)}
              title="Toggle provenance details"
              className="p-1.5 text-slate-400 hover:text-white rounded-lg hover:bg-surface-800 transition-colors"
            >
              {showDetails ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </button>
          </div>
        </div>
      )}

      {!isEditing &&
        (field.extraction_method === 'hybrid_conflict' || (!field.is_validated && field.validation_message)) && (
          <p className="mt-2 text-[11px] text-amber-300/90 bg-amber-500/10 border border-amber-500/20 rounded-md px-2.5 py-1">
            {field.validation_message}
          </p>
        )}

      {/* Expanded Provenance & Diagnosis Details */}
      {showDetails && (
        <div className="mt-3 pt-3 border-t border-slate-800/80 space-y-2 text-xs">
          <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono text-slate-400">
            <span>
              Method: <strong className="text-slate-200">{field.extraction_method || 'rule_based'}</strong>
            </span>
            <span>
              Source Page:{' '}
              <strong className="text-slate-200">
                {field.source_page !== null && field.source_page !== undefined
                  ? `Page ${field.source_page}`
                  : 'Page unavailable'}
              </strong>
            </span>
          </div>

          {(field.source_snippet || field.original_value) && (
            <div className="space-y-1">
              <div className="flex items-center justify-between">
                <span className="text-[10px] uppercase font-mono text-slate-400">
                  Source Evidence Snippet:
                </span>
                {field.is_edited && (
                  <span className="text-[10px] text-purple-300 font-medium">Preserved Evidence</span>
                )}
              </div>
              <p className="p-2 bg-surface-900 border border-slate-800 rounded-lg text-slate-300 font-mono text-[11px] whitespace-pre-wrap max-h-28 overflow-y-auto">
                {field.source_snippet || field.original_value}
              </p>
            </div>
          )}

          {field.validation_message && (
            <div className="flex items-start gap-1.5 text-[11px] text-slate-400 bg-surface-900/60 p-2 rounded-lg border border-slate-800/60">
              <span className="font-semibold text-slate-300 shrink-0">Diagnosis:</span>
              <span className={field.is_validated ? 'text-slate-300' : 'text-amber-300'}>
                {field.validation_message}
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
