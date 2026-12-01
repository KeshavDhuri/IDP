import React, { useState, useEffect } from 'react';
import {
  Sparkles,
  AlertTriangle,
  ShieldCheck,
  CheckCircle2,
  Tag,
  RefreshCw,
  Info,
} from 'lucide-react';
import { Card } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { ConfidenceIndicator } from '../extraction/ConfidenceIndicator';
import { DocumentTypeBadge, DOCUMENT_CATEGORIES, getCategoryMeta } from './DocumentTypeBadge';
import { documentsApi } from '../../services/api';
import { useToast } from '../../context/ToastContext';
import { extractApiErrorMessage } from '../../utils/errorMessage';

export function ClassificationPanel({
  document,
  classification,
  onClassify,
  onClassificationUpdated,
  isClassifying = false,
}) {
  const [selectedType, setSelectedType] = useState(
    classification?.document_type || document?.document_type || 'unknown'
  );
  const [isReviewing, setIsReviewing] = useState(false);
  const toast = useToast();

  useEffect(() => {
    setSelectedType(classification?.document_type || document?.document_type || 'unknown');
  }, [classification?.document_type, document?.document_type]);

  const canClassify = document?.status === 'completed';
  const hasClassification = Boolean(classification);
  const needsReview = Boolean(classification?.needs_review);
  const isManuallyReviewed = Boolean(classification?.is_manually_reviewed);

  const handleConfirmClassification = async () => {
    setIsReviewing(true);
    try {
      const updated = await documentsApi.reviewClassification(document.id, {});
      toast.success(`Classification confirmed as ${getCategoryMeta(updated.document_type).label}.`);
      if (onClassificationUpdated) onClassificationUpdated(updated);
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Failed to confirm classification.');
      toast.error(msg);
    } finally {
      setIsReviewing(false);
    }
  };

  const handleOverrideClassification = async () => {
    setIsReviewing(true);
    try {
      const updated = await documentsApi.reviewClassification(document.id, {
        document_type: selectedType,
      });
      toast.success(`Document category updated to ${getCategoryMeta(updated.document_type).label}.`);
      if (onClassificationUpdated) onClassificationUpdated(updated);
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Failed to update classification.');
      toast.error(msg);
    } finally {
      setIsReviewing(false);
    }
  };

  const getClassificationStatusBadge = () => {
    if (!hasClassification) {
      return <Badge variant="default" size="xs">Not Classified</Badge>;
    }
    if (isManuallyReviewed) {
      return (
        <Badge variant="success" size="xs" dot>
          Manually Verified
        </Badge>
      );
    }
    if (needsReview) {
      return (
        <Badge variant="warning" size="xs" dot>
          Review Required
        </Badge>
      );
    }
    return (
      <Badge variant="brand" size="xs" dot>
        Auto-Classified
      </Badge>
    );
  };

  return (
    <Card className="p-0 overflow-hidden space-y-0">
      {/* Header */}
      <div className="p-4 border-b border-slate-800 bg-surface-900 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Sparkles className="w-4 h-4 text-brand-400" />
          <h3 className="text-sm font-semibold text-white">Document Classification & Routing</h3>
          {getClassificationStatusBadge()}
        </div>

        <div className="flex items-center gap-2">
          {canClassify && (
            <Button
              size="xs"
              variant={hasClassification ? 'outline' : 'primary'}
              isLoading={isClassifying}
              onClick={() => onClassify && onClassify(false)}
              leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
              title={
                isManuallyReviewed
                  ? 'Manually verified classifications are preserved unless forced'
                  : 'Run deterministic classification engine'
              }
            >
              {hasClassification ? 'Re-classify' : 'Classify Document'}
            </Button>
          )}
        </div>
      </div>

      {/* Body */}
      <div className="p-4 space-y-4">
        {!canClassify ? (
          <div className="p-3 rounded-xl bg-surface-950/60 border border-slate-800 text-xs text-slate-400 flex items-center gap-2.5">
            <Info className="w-4 h-4 text-slate-400 shrink-0" />
            <span>Run the OCR & Text Extraction pipeline first before classifying this document.</span>
          </div>
        ) : !hasClassification ? (
          <div className="p-4 rounded-xl bg-surface-950/60 border border-slate-800 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
            <div className="space-y-1">
              <p className="text-xs font-semibold text-white">Document awaiting classification</p>
              <p className="text-[11px] text-slate-400">
                Analyze extracted text and structured entities to determine the document category and confidence score.
              </p>
            </div>
            <Button
              size="xs"
              variant="primary"
              isLoading={isClassifying}
              onClick={() => onClassify && onClassify(false)}
              leftIcon={<Sparkles className="w-3.5 h-3.5" />}
            >
              Run Classifier
            </Button>
          </div>
        ) : (
          <>
            {/* Top Summary Row */}
            <div className="flex flex-wrap items-center justify-between gap-4 p-3.5 rounded-xl bg-surface-950/70 border border-slate-800/80">
              <div className="space-y-1">
                <span className="text-[10px] uppercase tracking-wider font-mono text-slate-400 block">
                  Active Document Category
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  <DocumentTypeBadge documentType={classification.document_type} size="sm" />
                  {classification.predicted_document_type &&
                    classification.predicted_document_type !== classification.document_type && (
                      <span className="text-[11px] text-slate-400 font-mono">
                        (Machine predicted: {getCategoryMeta(classification.predicted_document_type).label})
                      </span>
                    )}
                </div>
              </div>

              <div className="space-y-1 text-right">
                <span className="text-[10px] uppercase tracking-wider font-mono text-slate-400 block">
                  Evidence Confidence
                </span>
                <ConfidenceIndicator score={classification.confidence_score} />
              </div>
            </div>

            {/* Low-Confidence Review Warning */}
            {needsReview && (
              <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
                <div className="flex items-start gap-2.5">
                  <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                  <div className="space-y-0.5">
                    <p className="text-xs font-semibold text-amber-300">
                      Low-Confidence Classification — Human Review Required
                    </p>
                    <p className="text-[11px] text-amber-200/80">
                      Confidence is below the verification threshold. Confirm the predicted category or override it below.
                    </p>
                  </div>
                </div>
                <Button
                  size="xs"
                  variant="outline"
                  isLoading={isReviewing}
                  onClick={handleConfirmClassification}
                  leftIcon={<ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />}
                >
                  Confirm Category
                </Button>
              </div>
            )}

            {/* Manual Review Preserved Indicator */}
            {isManuallyReviewed && (
              <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex items-center gap-2.5 text-xs text-emerald-300">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                <span>
                  Classification manually verified
                  {classification.reviewed_at
                    ? ` on ${new Date(classification.reviewed_at).toLocaleString()}`
                    : ''}
                  . Automatic reclassification will preserve this decision.
                </span>
              </div>
            )}

            {/* Explainability: Reason + Matched Keywords */}
            <div className="space-y-3">
              {classification.classification_reason && (
                <div className="p-3 rounded-xl bg-surface-950/60 border border-slate-800/80 space-y-1">
                  <span className="text-[10px] uppercase tracking-wider font-mono text-slate-400">
                    Classification Rationale
                  </span>
                  <p className="text-xs text-slate-200 leading-relaxed">
                    {classification.classification_reason}
                  </p>
                </div>
              )}

              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-[10px] uppercase tracking-wider font-mono text-slate-400 flex items-center gap-1.5">
                    <Tag className="w-3 h-3 text-brand-400" />
                    Matched Evidence Signals ({classification.matched_keywords?.length || 0})
                  </span>
                  {classification.processing_time_ms !== null &&
                    classification.processing_time_ms !== undefined && (
                      <span className="text-[10px] font-mono text-slate-400">
                        {classification.processing_time_ms} ms
                      </span>
                    )}
                </div>

                {classification.matched_keywords && classification.matched_keywords.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {classification.matched_keywords.map((kw, idx) => (
                      <span
                        key={`${kw}-${idx}`}
                        className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-surface-850 border border-slate-700/80 text-slate-300"
                      >
                        {kw}
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="text-[11px] text-slate-400 italic">
                    No category-specific keywords or structural patterns matched.
                  </p>
                )}
              </div>
            </div>

            {/* Human Oversight / Manual Override Control */}
            <div className="pt-3 border-t border-slate-800/80 flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
              <div className="flex items-center gap-2 flex-1">
                <label
                  htmlFor="manual-category-select"
                  className="text-[11px] text-slate-400 shrink-0"
                >
                  Human Oversight:
                </label>
                <select
                  id="manual-category-select"
                  value={selectedType}
                  onChange={(e) => setSelectedType(e.target.value)}
                  className="bg-surface-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500 flex-1 max-w-xs"
                >
                  {DOCUMENT_CATEGORIES.map((cat) => (
                    <option key={cat.value} value={cat.value}>
                      {cat.label}
                    </option>
                  ))}
                </select>
              </div>
              <Button
                size="xs"
                variant="outline"
                isLoading={isReviewing}
                onClick={handleOverrideClassification}
                leftIcon={<ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />}
              >
                {selectedType === classification.document_type ? 'Verify Category' : 'Override & Verify'}
              </Button>
            </div>
          </>
        )}
      </div>
    </Card>
  );
}

