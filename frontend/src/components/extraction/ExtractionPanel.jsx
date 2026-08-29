import React, { useState } from 'react';
import { Layers, Sparkles, RefreshCw, Copy, Check, ShieldCheck, AlertTriangle } from 'lucide-react';
import { Card } from '../ui/Card';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { ExtractionField } from './ExtractionField';
import { useToast } from '../../context/ToastContext';

export function ExtractionPanel({
  fields = [],
  documentId,
  onExtract,
  isExtracting = false,
}) {
  const [copiedAll, setCopiedAll] = useState(false);
  const toast = useToast();

  const handleCopyJSON = () => {
    if (!fields || fields.length === 0) return;
    const jsonStr = JSON.stringify(fields, null, 2);
    navigator.clipboard.writeText(jsonStr);
    setCopiedAll(true);
    toast.success('Extracted fields JSON copied to clipboard.');
    setTimeout(() => setCopiedAll(false), 2000);
  };

  // Group fields into domain categories
  const categories = {
    contact: {
      title: 'Contact Information',
      keys: ['full_name', 'email', 'phone', 'location', 'linkedin_url', 'github_url'],
    },
    education: {
      title: 'Academic & Qualifications',
      keys: ['degree', 'institution', 'specialization', 'cgpa', 'percentage', 'graduation_year'],
    },
    skills: {
      title: 'Technical Skills & Competencies',
      keys: ['skills'],
    },
    general: {
      title: 'Chronology & General',
      keys: ['dates'],
    },
  };

  const reviewCount = fields.filter((f) => f.needs_review).length;
  const highConfCount = fields.filter((f) => f.confidence_score >= 0.85).length;

  return (
    <Card className="p-0 overflow-hidden space-y-0 flex flex-col h-full">
      {/* Header Bar */}
      <div className="p-4 border-b border-slate-800 bg-surface-900 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-brand-400" />
            <h3 className="text-sm font-semibold text-white">Structured Entities</h3>
            <Badge variant="brand" size="xs">{fields.length} Fields</Badge>
            {reviewCount > 0 && (
              <Badge variant="warning" size="xs" dot>
                {reviewCount} Review Needed
              </Badge>
            )}
          </div>
          <p className="text-[11px] text-slate-400 mt-0.5">
            Deterministic rule-based field parsing and validation
          </p>
        </div>

        {/* Action Buttons */}
        <div className="flex items-center gap-2">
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
            onClick={() => onExtract && onExtract(documentId)}
            leftIcon={<Sparkles className="w-3.5 h-3.5" />}
          >
            {fields.length > 0 ? 'Re-extract Fields' : 'Extract Fields'}
          </Button>
        </div>
      </div>

      {/* Stats KPI Strip */}
      {fields.length > 0 && (
        <div className="grid grid-cols-3 divide-x divide-slate-800 border-b border-slate-800 bg-surface-950/60 text-center py-2">
          <div>
            <span className="text-[10px] text-slate-400 block">Total Fields</span>
            <span className="text-xs font-mono font-bold text-white">{fields.length}</span>
          </div>
          <div>
            <span className="text-[10px] text-slate-400 block">High Confidence</span>
            <span className="text-xs font-mono font-bold text-emerald-400">{highConfCount}</span>
          </div>
          <div>
            <span className="text-[10px] text-slate-400 block">Requires Review</span>
            <span className="text-xs font-mono font-bold text-amber-400">{reviewCount}</span>
          </div>
        </div>
      )}

      {/* Fields List Container */}
      <div className="p-4 space-y-5 overflow-y-auto max-h-[580px]">
        {fields.length === 0 ? (
          <div className="p-10 text-center space-y-3">
            <div className="w-12 h-12 rounded-2xl bg-surface-800 border border-slate-700 flex items-center justify-center mx-auto text-slate-400">
              <Layers className="w-6 h-6" />
            </div>
            <div className="space-y-1">
              <h4 className="text-sm font-semibold text-white">No structured fields extracted yet</h4>
              <p className="text-xs text-slate-400 max-w-sm mx-auto">
                Trigger the Phase 7 structured extractor to convert raw text into verified contact, education, and skills fields.
              </p>
            </div>
            <Button
              size="sm"
              variant="primary"
              isLoading={isExtracting}
              onClick={() => onExtract && onExtract(documentId)}
              leftIcon={<Sparkles className="w-4 h-4" />}
            >
              Extract Structured Fields
            </Button>
          </div>
        ) : (
          Object.entries(categories).map(([catKey, cat]) => {
            const catFields = fields.filter((f) => cat.keys.includes(f.field_name));
            if (catFields.length === 0) return null;

            return (
              <div key={catKey} className="space-y-2.5">
                <div className="flex items-center gap-2 border-b border-slate-800/80 pb-1">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    {cat.title}
                  </span>
                  <span className="text-[10px] text-slate-400">({catFields.length})</span>
                </div>
                <div className="space-y-2">
                  {catFields.map((field) => (
                    <ExtractionField key={field.id} field={field} />
                  ))}
                </div>
              </div>
            );
          })
        )}
      </div>
    </Card>
  );
}
