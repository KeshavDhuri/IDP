import React from 'react';
import {
  CheckCircle2,
  Clock,
  AlertCircle,
  Loader2,
  FileUp,
  LayoutGrid,
  Cpu,
  Layers,
  Tags,
  GitBranch,
  RotateCcw,
  XCircle,
  SkipForward,
} from 'lucide-react';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';

const JOB_STATUS_BADGES = {
  queued: { label: 'Queued', variant: 'default' },
  running: { label: 'Running', variant: 'info' },
  retry_scheduled: { label: 'Retry Scheduled', variant: 'warning' },
  succeeded: { label: 'Succeeded', variant: 'success' },
  failed: { label: 'Failed', variant: 'danger' },
  cancelling: { label: 'Cancelling', variant: 'warning' },
  cancelled: { label: 'Cancelled', variant: 'default' },
};

export const PIPELINE_STAGE_DEFS = [
  {
    id: 'document_validation',
    shortLabel: 'Validated',
    title: '1. Document Validation & Storage',
    description: 'Verifies physical source artifact and protected human checkpoints',
    icon: FileUp,
  },
  {
    id: 'text_extraction',
    shortLabel: 'Text / OCR',
    title: '2. Native PDF Text & OCR Extraction',
    description: 'PyMuPDF stream extraction with automatic Tesseract OCR fallback',
    icon: Cpu,
  },
  {
    id: 'layout_analysis',
    shortLabel: 'Layout',
    title: '3. Layout-Aware Geometry Analysis',
    description: 'Block, line, word bounding boxes and conservative table alignment',
    icon: LayoutGrid,
  },
  {
    id: 'classification',
    shortLabel: 'Classified',
    title: '4. Intelligent Document Classification',
    description: 'Explainable categorization respecting manual confirmations',
    icon: Tags,
  },
  {
    id: 'structured_extraction',
    shortLabel: 'Extracted',
    title: '5. Hybrid Extraction, Verification & Validation',
    description: 'Rule/AI/Hybrid extraction, evidence grounding, and domain reconciliation',
    icon: Layers,
  },
  {
    id: 'workflow_routing',
    shortLabel: 'Review',
    title: '6. Workflow Evaluation & Review Routing',
    description: 'Queue routing while protecting human review decisions',
    icon: GitBranch,
  },
];

export function derivePipelineStages({
  document,
  extraction,
  classification = null,
  workflow = null,
  fields = [],
  job = null,
  jobHistory = [],
  isProcessing = false,
  isClassifying = false,
  isExtracting = false,
}) {
  const historyByStage = {};
  for (const h of jobHistory || []) {
    if (!historyByStage[h.stage_name] || h.id > historyByStage[h.stage_name].id) {
      historyByStage[h.stage_name] = h;
    }
  }
  const completedList = Array.isArray(job?.completed_stages) ? job.completed_stages : [];

  const hasPendingFieldReviews = Array.isArray(fields) && fields.some((f) => f.needs_review);

  return PIPELINE_STAGE_DEFS.map((stage) => {
    const hist = historyByStage[stage.id];
    let status = 'pending';

    if (job) {
      if (hist?.status === 'skipped') status = 'skipped';
      else if (hist?.status === 'completed' || completedList.includes(stage.id)) status = 'completed';
      else if (hist?.status === 'failed' || (job.status === 'failed' && job.current_stage === stage.id)) status = 'failed';
      else if (job.current_stage === stage.id && ['running', 'cancelling'].includes(job.status)) status = 'running';
    } else if (stage.id === 'document_validation') {
      status = document ? 'completed' : 'pending';
    } else if (stage.id === 'text_extraction') {
      if (isProcessing) status = 'running';
      else if (extraction?.raw_text || document?.status === 'completed') status = 'completed';
      else status = document?.status === 'failed' ? 'failed' : 'pending';
    }

    // Reconcile review-bearing stages against live classification, field approvals, and workflow state
    if (stage.id === 'classification') {
      if (isClassifying) status = 'running';
      else if (classification) {
        status =
          classification.needs_review && !classification.is_manually_reviewed
            ? 'active'
            : 'completed';
      }
    } else if (stage.id === 'structured_extraction') {
      if (isExtracting) status = 'running';
      else if (fields.length > 0) {
        status = hasPendingFieldReviews ? 'active' : 'completed';
      }
    } else if (stage.id === 'workflow_routing' && workflow) {
      if (workflow.workflow_status === 'failed' || workflow.workflow_status === 'rejected') {
        status = 'failed';
      } else if (
        (workflow.workflow_status === 'approved' || workflow.workflow_status === 'completed') &&
        !hasPendingFieldReviews
      ) {
        status = 'completed';
      } else if (
        ['awaiting_review', 'processing', 'approved'].includes(workflow.workflow_status) ||
        hasPendingFieldReviews
      ) {
        status = 'active';
      }
    }

    let detail = 'Pending';
    if (status === 'skipped') {
      detail = hist?.message || 'Skipped';
    } else if (hist?.message) {
      const dur = hist.duration_ms !== null && hist.duration_ms !== undefined ? ` (${hist.duration_ms}ms)` : '';
      detail = `${hist.message}${dur}`;
    } else if (stage.id === 'workflow_routing' && workflow) {
      detail = `${workflow.assigned_queue} (${workflow.workflow_status})`;
    } else if (stage.id === 'structured_extraction' && fields.length > 0) {
      detail = `${fields.length} field(s) extracted`;
    } else if (stage.id === 'classification' && classification) {
      detail = `${classification.document_type.toUpperCase()} (${Math.round((classification.confidence_score || 0) * 100)}%)${classification.needs_review ? ' · review recommended' : ''}`;
    }

    return {
      ...stage,
      label: stage.shortLabel,
      status,
      detail,
      historyEntry: hist || null,
    };
  });
}

export function ProcessingPipeline({
  document,
  extraction,
  classification = null,
  workflow = null,
  fields = [],
  job = null,
  jobHistory = [],
  onRetryJob = null,
  onCancelJob = null,
  isJobActionLoading = false,
  isProcessing = false,
  isClassifying = false,
  isExtracting = false,
  selectedStageId = null,
}) {
  const stages = derivePipelineStages({
    document,
    extraction,
    classification,
    workflow,
    fields,
    job,
    jobHistory,
    isProcessing,
    isClassifying,
    isExtracting,
  });

  const jobIsActive = Boolean(
    job && ['queued', 'running', 'retry_scheduled', 'cancelling'].includes(job.status)
  );
  const canCancelJob = Boolean(job && ['queued', 'running', 'retry_scheduled'].includes(job.status));
  const canRetryJob = Boolean(job && ['failed', 'cancelled'].includes(job.status));

  const getStepIcon = (status) => {
    switch (status) {
      case 'completed':
        return <CheckCircle2 className="w-4 h-4 text-status-success shrink-0" aria-hidden="true" />;
      case 'skipped':
        return <SkipForward className="w-4 h-4 text-ink-muted shrink-0" aria-hidden="true" />;
      case 'running':
        return <Loader2 className="w-4 h-4 text-status-info animate-spin shrink-0" aria-hidden="true" />;
      case 'failed':
        return <AlertCircle className="w-4 h-4 text-status-danger shrink-0" aria-hidden="true" />;
      case 'pending':
      default:
        return <Clock className="w-4 h-4 text-ink-muted shrink-0" aria-hidden="true" />;
    }
  };

  const jobBadge = job ? JOB_STATUS_BADGES[job.status] || { label: job.status, variant: 'default' } : null;

  return (
    <div className="bg-panel border border-edge rounded-lg overflow-hidden">
      <div className="px-4 py-3 border-b border-edge bg-subtle flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-ink">Pipeline Execution Lifecycle</h2>
          <p className="text-xs text-ink-muted font-mono tabular-nums mt-0.5">
            {job
              ? `Job #${job.id} · Attempt ${job.attempt_count}/${job.max_attempts} · Mode: ${(job.executed_extraction_mode || job.requested_extraction_mode).replace(/_/g, ' ')}`
              : 'Multi-stage deterministic and AI-assisted document pipeline'}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {jobBadge ? (
            <Badge variant={jobBadge.variant} size="xs" dot>
              {jobBadge.label} ({job.progress_percentage}%)
            </Badge>
          ) : (
            <Badge
              variant={
                document?.status === 'completed'
                  ? 'success'
                  : document?.status === 'failed'
                    ? 'danger'
                    : document?.status === 'processing'
                      ? 'warning'
                      : 'default'
              }
              size="xs"
              dot
            >
              {document?.status || 'unknown'}
            </Badge>
          )}
        </div>
      </div>

      <div className="p-4 space-y-4">
        {/* Live Job Progress Bar & Actions */}
        {job && (
          <div className="space-y-2.5 p-3 rounded-md bg-subtle border border-edge">
            <div className="flex items-center justify-between text-xs font-mono">
              <span className="text-ink-secondary">
                Stage: <strong className="text-ink">{job.current_stage}</strong>
              </span>
              <span className="text-accent-secondary font-semibold tabular-nums">
                {job.progress_percentage}%
              </span>
            </div>
            <div className="w-full bg-hover rounded-full h-2 overflow-hidden">
              <div
                className={`h-full transition-all duration-300 rounded-full ${
                  job.status === 'failed'
                    ? 'bg-status-danger'
                    : job.status === 'cancelled'
                      ? 'bg-ink-muted'
                      : job.status === 'succeeded'
                        ? 'bg-status-success'
                        : 'bg-accent'
                }`}
                style={{ width: `${job.progress_percentage}%` }}
              />
            </div>

            {job.error_message && (
              <div
                role="alert"
                className="p-2.5 rounded-md bg-status-danger-bg border border-status-danger/30 text-xs text-status-danger flex items-start gap-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                <div className="min-w-0 break-words">
                  {job.error_code && (
                    <span className="font-mono font-semibold mr-1.5">[{job.error_code}]</span>
                  )}
                  <span>{job.error_message}</span>
                </div>
              </div>
            )}

            {(canCancelJob || canRetryJob) && (
              <div className="flex items-center justify-end gap-2 pt-1">
                {canCancelJob && onCancelJob && (
                  <Button
                    size="xs"
                    variant="outline"
                    isLoading={isJobActionLoading}
                    onClick={() => onCancelJob(job.id)}
                    leftIcon={<XCircle className="w-3.5 h-3.5 text-status-danger" />}
                  >
                    Cancel Job
                  </Button>
                )}
                {canRetryJob && onRetryJob && (
                  <Button
                    size="xs"
                    variant="primary"
                    isLoading={isJobActionLoading}
                    onClick={() => onRetryJob(job.id)}
                    leftIcon={<RotateCcw className="w-3.5 h-3.5" />}
                  >
                    Retry Job
                  </Button>
                )}
              </div>
            )}
          </div>
        )}

        {/* Flat Ledger Stage Rows */}
        <div className="border border-edge rounded-md divide-y divide-edge overflow-hidden">
          {stages.map((stage) => {
            const StepIcon = stage.icon;
            const isHighlighted = selectedStageId === stage.id;
            return (
              <div
                key={stage.id}
                className={`flex items-start gap-3 p-3 text-xs transition-colors ${
                  isHighlighted
                    ? 'bg-subtle'
                    : stage.status === 'failed'
                      ? 'bg-status-danger-bg/60'
                      : 'bg-panel'
                }`}
              >
                <div className="mt-0.5 shrink-0">{getStepIcon(stage.status)}</div>
                <div className="flex-1 min-w-0">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="font-semibold text-ink flex items-center gap-1.5">
                      <StepIcon className="w-3.5 h-3.5 text-accent shrink-0" aria-hidden="true" />
                      <span>{stage.title}</span>
                    </h4>
                    <span
                      className={`text-[11px] font-mono truncate max-w-[240px] ${
                        stage.status === 'failed' ? 'text-status-danger font-medium' : 'text-ink-muted'
                      }`}
                      title={stage.detail}
                    >
                      {stage.detail}
                    </span>
                  </div>
                  <p className="text-[11px] text-ink-muted mt-0.5">{stage.description}</p>
                </div>
              </div>
            );
          })}
        </div>

        {jobIsActive && (
          <p className="text-[11px] text-ink-muted font-mono text-center">
            Auto-polling active job status...
          </p>
        )}
      </div>
    </div>
  );
}
