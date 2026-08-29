import React, { useState } from 'react';
import { Copy, Check, CheckCircle2, AlertTriangle, AlertCircle, Sparkles, ChevronDown, ChevronUp } from 'lucide-react';
import { ConfidenceIndicator } from './ConfidenceIndicator';
import { Badge } from '../ui/Badge';
import { useToast } from '../../context/ToastContext';

export function ExtractionField({ field }) {
  const [copied, setCopied] = useState(false);
  const [showDetails, setShowDetails] = useState(false);
  const toast = useToast();

  const handleCopy = (e) => {
    e.stopPropagation();
    if (!field.field_value) return;
    navigator.clipboard.writeText(field.field_value);
    setCopied(true);
    toast.success(`Copied ${field.field_name}: "${field.field_value}"`);
    setTimeout(() => setCopied(false), 2000);
  };

  // Format field name: 'full_name' -> 'Full Name'
  const formatFieldName = (name) => {
    if (!name) return '';
    return name
      .replace(/_/g, ' ')
      .replace(/\b\w/g, (l) => l.toUpperCase());
  };

  return (
    <div
      className={`p-3.5 sm:p-4 rounded-xl border transition-all ${
        field.needs_review
          ? 'bg-amber-500/5 border-amber-500/30'
          : 'bg-surface-950/60 border-slate-800/80 hover:border-slate-700/80'
      }`}
    >
      {/* Top Header: Field Name & Badges */}
      <div className="flex items-center justify-between gap-2 pb-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-bold text-slate-200 tracking-tight">
            {formatFieldName(field.field_name)}
          </span>
          <span className="text-[10px] font-mono text-slate-400">({field.field_name})</span>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {field.needs_review && (
            <Badge variant="warning" size="xs" dot>
              Review Flag
            </Badge>
          )}
          {field.is_validated ? (
            <Badge variant="success" size="xs">Validated</Badge>
          ) : (
            <Badge variant="danger" size="xs">Unvalidated</Badge>
          )}
          <ConfidenceIndicator score={field.confidence_score} />
        </div>
      </div>

      {/* Extracted Value Display */}
      <div className="flex items-center justify-between gap-3 pt-1">
        <div className="flex-1 min-w-0">
          <p className="text-sm font-medium text-white break-words">
            {field.field_value || <span className="text-slate-400 italic">No value</span>}
          </p>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            onClick={handleCopy}
            title="Copy value"
            className="p-1.5 text-slate-400 hover:text-white rounded-lg hover:bg-surface-800 transition-colors"
          >
            {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
          </button>
          <button
            onClick={() => setShowDetails(!showDetails)}
            title="Toggle details"
            className="p-1.5 text-slate-400 hover:text-white rounded-lg hover:bg-surface-800 transition-colors"
          >
            {showDetails ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>
        </div>
      </div>

      {/* Expanded Diagnosis & Raw Match Details */}
      {showDetails && (
        <div className="mt-3 pt-3 border-t border-slate-800/80 space-y-2 text-xs">
          {field.original_value && (
            <div className="space-y-1">
              <span className="text-[10px] uppercase font-mono text-slate-400">Raw OCR Match:</span>
              <p className="p-2 bg-surface-900 border border-slate-800 rounded-lg text-slate-300 font-mono text-[11px] whitespace-pre-wrap max-h-28 overflow-y-auto">
                {field.original_value}
              </p>
            </div>
          )}

          {field.validation_message && (
            <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
              <span className="font-semibold text-slate-300">Validation:</span>
              <span>{field.validation_message}</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
