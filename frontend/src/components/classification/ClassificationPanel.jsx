import React, { useState, useEffect } from 'react';
import {
  Tags,
  AlertTriangle,
  ShieldCheck,
  CheckCircle2,
  Tag,
  RefreshCw,
  Info,
} from 'lucide-react';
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
      <Badge variant="info" size="xs" dot>
        Auto-Classified
      </Badge>
    );
  };

  return (
    <section className="bg-panel border border-edge rounded-lg overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-edge bg-subtle flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Tags className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-ink">Document Classification &amp; Routing</h2>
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
      <div className="p-4 space-y-3.5">
        {!canClassify ? (
          <div className="p-3 rounded-md bg-subtle border border-edge text-xs text-ink-muted flex items-center gap-2.5">
            <Info className="w-4 h-4 text-ink-muted shrink-0" aria-hidden="true" />
            <span>Run the OCR & Text Extraction pipeline first before classifying this document.</span>
          </div>
        ) : !hasClassification ? (
          <div className="p-3.5 rounded-md bg-subtle border border-edge flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
            <div className="space-y-0.5">
              <p className="text-xs font-semibold text-ink">Document awaiting classification</p>
              <p className="text-[11px] text-ink-muted">
                Analyze extracted text and structured entities to determine category and confidence score.
              </p>
            </div>
            <Button
              size="xs"
              variant="primary"
              isLoading={isClassifying}
              onClick={() => onClassify && onClassify(false)}
              leftIcon={<Tags className="w-3.5 h-3.5" />}
            >
              Run Classifier
            </Button>
          </div>
        ) : (
          <>
            {/* Category vs Confidence Strip */}
            <div className="flex flex-wrap items-center justify-between gap-4 py-2.5 border-y border-edge">
              <div className="space-y-1">
                <span className="text-[11px] uppercase tracking-wider font-mono text-ink-muted block">
                  Active Document Category
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  <DocumentTypeBadge documentType={classification.document_type} size="sm" />
                  {classification.predicted_document_type &&
                    classification.predicted_document_type !== classification.document_type && (
                      <span className="text-[11px] text-ink-muted font-mono">
                        (Predicted: {getCategoryMeta(classification.predicted_document_type).label})
                      </span>
                    )}
                </div>
              </div>

              <div className="space-y-1 sm:text-right">
                <span className="text-[11px] uppercase tracking-wider font-mono text-ink-muted block">
                  Classification Confidence
                </span>
                <ConfidenceIndicator score={classification.confidence_score} />
              </div>
            </div>

            {/* Low-Confidence Review Warning */}
            {needsReview && (
              <div className="p-3 rounded-md bg-status-warning-bg border border-status-warning/30 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
                <div className="flex items-start gap-2.5">
                  <AlertTriangle className="w-4 h-4 text-status-warning shrink-0 mt-0.5" aria-hidden="true" />
                  <div className="space-y-0.5">
                    <p className="text-xs font-semibold text-status-warning">
                      Low-Confidence Classification — Human Review Required
                    </p>
                    <p className="text-[11px] text-ink-secondary">
                      Confidence is below the verification threshold. Confirm the predicted category or override it below.
                    </p>
                  </div>
                </div>
                <Button
                  size="xs"
                  variant="outline"
                  isLoading={isReviewing}
                  onClick={handleConfirmClassification}
                  leftIcon={<ShieldCheck className="w-3.5 h-3.5 text-status-success" />}
                >
                  Confirm Category
                </Button>
              </div>
            )}

            {/* Manual Review Preserved Indicator */}
            {isManuallyReviewed && (
              <div className="p-3 rounded-md bg-status-success-bg border border-status-success/30 flex items-center gap-2.5 text-xs text-status-success">
                <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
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
            <div className="space-y-2.5">
              {classification.classification_reason && (
                <div className="py-2 border-b border-edge space-y-1">
                  <span className="text-xs uppercase tracking-wider font-mono text-ink-muted block">
                    Classification Rationale
                  </span>
                  <p className="text-xs text-ink-secondary leading-relaxed">
                    {classification.classification_reason}
                  </p>
                </div>
              )}

              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] uppercase tracking-wider font-mono text-ink-muted flex items-center gap-1.5">
                    <Tag className="w-3 h-3 text-accent" aria-hidden="true" />
                    Matched Evidence Signals ({classification.matched_keywords?.length || 0})
                  </span>
                  {classification.processing_time_ms !== null &&
                    classification.processing_time_ms !== undefined && (
                      <span className="text-[11px] font-mono text-ink-muted tabular-nums">
                        {classification.processing_time_ms} ms
                      </span>
                    )}
                </div>

                {classification.matched_keywords && classification.matched_keywords.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {classification.matched_keywords.map((kw, idx) => (
                      <span
                        key={`${kw}-${idx}`}
                        className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-subtle border border-edge text-ink-secondary"
                      >
                        {kw}
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="text-[11px] text-ink-muted italic">
                    No category-specific keywords or structural patterns matched.
                  </p>
                )}
              </div>
            </div>

            {/* Human Oversight / Manual Override Control */}
            <div className="pt-3 border-t border-edge flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-2.5">
              <div className="flex items-center gap-2 flex-1 min-w-0">
                <label
                  htmlFor="manual-category-select"
                  className="text-xs text-ink-secondary shrink-0 font-medium"
                >
                  Human Oversight:
                </label>
                <select
                  id="manual-category-select"
                  value={selectedType}
                  onChange={(e) => setSelectedType(e.target.value)}
                  className="bg-panel border border-edge-strong/70 rounded-md px-2.5 py-1.5 text-xs text-ink focus:outline-none focus:ring-2 focus:ring-accent-secondary flex-1 min-w-0 max-w-xs"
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
                leftIcon={<ShieldCheck className="w-3.5 h-3.5 text-status-success" />}
              >
                {selectedType === classification.document_type ? 'Verify Category' : 'Override & Verify'}
              </Button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}

