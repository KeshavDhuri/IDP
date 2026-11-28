import React from 'react';
import {
  CheckCircle2,
  Clock,
  AlertCircle,
  Loader2,
  FileUp,
  Sparkles,
  Cpu,
  Layers,
  ShieldCheck,
  GitBranch,
  RotateCcw,
  XCircle,
  SkipForward,
} from 'lucide-react';
import { Card } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';

const JOB_STATUS_BADGES = {
  queued: { label: 'Queued', variant: 'default' },
  running: { label: 'Running', variant: 'brand' },
  retry_scheduled: { label: 'Retry Scheduled', variant: 'warning' },
  succeeded: { label: 'Succeeded', variant: 'success' },
  failed: { label: 'Failed', variant: 'danger' },
  cancelling: { label: 'Cancelling', variant: 'warning' },
  cancelled: { label: 'Cancelled', variant: 'default' },
};

const PIPELINE_STAGE_DEFS = [
  {
    id: 'document_validation',
    title: '1. Document Validation & Storage',
    description: 'Verifies physical source artifact and protected human checkpoints',
    icon: FileUp,
  },
  {
    id: 'text_extraction',
    title: '2. Native PDF Text & OCR Extraction',
    description: 'PyMuPDF stream extraction with automatic Tesseract OCR fallback',
    icon: Cpu,
  },
  {
    id: 'layout_analysis',
    title: '3. Layout-Aware Geometry Analysis',
    description: 'Block, line, word bounding boxes and conservative table alignment',
    icon: Sparkles,
  },
  {
    id: 'classification',
    title: '4. Intelligent Document Classification',
    description: 'Explainable categorization respecting manual confirmations',
    icon: Sparkles,
  },
  {
    id: 'structured_extraction',
    title: '5. Hybrid Extraction, Verification & Validation',
    description: 'Rule/AI/Hybrid extraction, evidence grounding, and domain reconciliation',
    icon: Layers,
  },
  {
    id: 'workflow_routing',
    title: '6. Workflow Evaluation & Review Routing',
    description: 'Queue routing while protecting human review decisions',
    icon: GitBranch,
  },
];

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
}) {
  const historyByStage = {};
  for (const h of jobHistory || []) {
    if (!historyByStage[h.stage_name] || h.id > historyByStage[h.stage_name].id) {
      historyByStage[h.stage_name] = h;
    }
  }

  const completedList = Array.isArray(job?.completed_stages) ? job.completed_stages : [];
  const jobIsActive = Boolean(
    job && ['queued', 'running', 'retry_scheduled', 'cancelling'].includes(job.status)
  );
  const canCancelJob = Boolean(job && ['queued', 'running', 'retry_scheduled'].includes(job.status));
  const canRetryJob = Boolean(job && ['failed', 'cancelled'].includes(job.status));

  const getStageStatus = (stageId) => {
    if (job) {
      const hist = historyByStage[stageId];
      if (hist?.status === 'skipped') return 'skipped';
      if (hist?.status === 'completed' || completedList.includes(stageId)) return 'completed';
      if (hist?.status === 'failed' || (job.status === 'failed' && job.current_stage === stageId)) {
        return 'failed';
      }
      if (job.current_stage === stageId && ['running', 'cancelling'].includes(job.status)) {
        return 'running';
      }
      return 'pending';
    }

    // Legacy fallback view when no ProcessingJob exists yet
    if (stageId === 'document_validation') return document ? 'completed' : 'pending';
    if (stageId === 'text_extraction') {
      if (isProcessing) return 'running';
      if (extraction?.raw_text || document?.status === 'completed') return 'completed';
      return document?.status === 'failed' ? 'failed' : 'pending';
    }
    if (stageId === 'layout_analysis') return 'pending';
    if (stageId === 'classification') {
      if (isClassifying) return 'running';
      if (classification) return classification.needs_review ? 'failed' : 'completed';
      return 'pending';
    }
    if (stageId === 'structured_extraction') {
      if (isExtracting) return 'running';
      return fields.length > 0 ? 'completed' : 'pending';
    }
    if (stageId === 'workflow_routing') {
      if (!workflow) return 'pending';
      if (workflow.workflow_status === 'failed' || workflow.workflow_status === 'rejected') return 'failed';
      if (workflow.workflow_status === 'completed' || workflow.workflow_status === 'approved') return 'completed';
      if (workflow.workflow_status === 'awaiting_review') return 'failed';
      return 'running';
    }
    return 'pending';
  };

  const getStageDetail = (stageId) => {
    const hist = historyByStage[stageId];
    if (hist?.message) {
      const dur = hist.duration_ms !== null && hist.duration_ms !== undefined ? ` (${hist.duration_ms}ms)` : '';
      return `${hist.message}${dur}`;
    }
    if (stageId === 'workflow_routing' && workflow) {
      return `${workflow.assigned_queue} (${workflow.workflow_status})`;
    }
    if (stageId === 'structured_extraction' && fields.length > 0) {
      return `${fields.length} field(s) extracted`;
    }
    if (stageId === 'classification' && classification) {
      return `${classification.document_type.toUpperCase()} (${Math.round((classification.confidence_score || 0) * 100)}%)`;
    }
    return 'Pending';
  };

  const getStepIcon = (status) => {
    switch (status) {
      case 'completed':
        return <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />;
      case 'skipped':
        return <SkipForward className="w-5 h-5 text-slate-400 shrink-0" />;
      case 'running':
        return <Loader2 className="w-5 h-5 text-brand-400 animate-spin shrink-0" />;
      case 'failed':
        return <AlertCircle className="w-5 h-5 text-rose-400 shrink-0" />;
      case 'pending':
      default:
        return <Clock className="w-5 h-5 text-slate-400 shrink-0" />;
    }
  };

  const jobBadge = job ? JOB_STATUS_BADGES[job.status] || { label: job.status, variant: 'default' } : null;

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800">
        <div>
          <h3 className="text-sm font-semibold text-white">Pipeline Execution Lifecycle</h3>
          <p className="text-xs text-slate-400">
            {job
              ? `Job #${job.id} • Attempt ${job.attempt_count}/${job.max_attempts} • Mode: ${(job.executed_extraction_mode || job.requested_extraction_mode).replace(/_/g, ' ')}`
              : 'Unified multi-stage document intelligence progress'}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {jobBadge ? (
            <Badge variant={jobBadge.variant} size="xs" dot>
              {jobBadge.label} ({job.progress_percentage}%)
            </Badge>
          ) : (
            <Badge
              variant={document?.status === 'completed' ? 'success' : document?.status === 'processing' ? 'warning' : 'default'}
              size="xs"
              dot
            >
              {document?.status?.toUpperCase() || 'UNKNOWN'}
            </Badge>
          )}
        </div>
      </div>

      {/* Live Job Progress Bar & Actions */}
      {job && (
        <div className="space-y-2.5 p-3 rounded-xl bg-surface-950/80 border border-slate-800">
          <div className="flex items-center justify-between text-xs">
            <span className="font-mono text-slate-300">
              Stage: <strong className="text-white">{job.current_stage}</strong>
            </span>
            <span className="font-mono text-brand-300 font-semibold">{job.progress_percentage}%</span>
          </div>
          <div className="w-full bg-slate-800 rounded-full h-2 overflow-hidden">
            <div
              className={`h-full transition-all duration-300 rounded-full ${
                job.status === 'failed'
                  ? 'bg-rose-500'
                  : job.status === 'cancelled'
                  ? 'bg-slate-500'
                  : job.status === 'succeeded'
                  ? 'bg-emerald-500'
                  : 'bg-brand-500'
              }`}
              style={{ width: `${job.progress_percentage}%` }}
            />
          </div>

          {job.error_message && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-[11px] text-rose-200 flex items-start gap-2">
              <AlertCircle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" />
              <div>
                {job.error_code && <span className="font-mono font-semibold mr-1.5">[{job.error_code}]</span>}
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
                  leftIcon={<XCircle className="w-3.5 h-3.5 text-rose-400" />}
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

      {/* Stage Stepper */}
      <div className="space-y-3 relative before:absolute before:left-4 before:top-4 before:bottom-4 before:w-0.5 before:bg-slate-800">
        {PIPELINE_STAGE_DEFS.map((stage) => {
          const StepIcon = stage.icon;
          const st = getStageStatus(stage.id);
          const detail = getStageDetail(stage.id);

          return (
            <div
              key={stage.id}
              className={`relative flex items-start gap-4 p-3 rounded-xl border transition-all ${
                st === 'completed'
                  ? 'bg-surface-950/60 border-slate-800 text-slate-200'
                  : st === 'skipped'
                  ? 'bg-surface-950/30 border-slate-800/60 text-slate-400'
                  : st === 'running'
                  ? 'bg-brand-500/5 border-brand-500/30 text-white'
                  : st === 'failed'
                  ? 'bg-rose-500/5 border-rose-500/30 text-rose-200'
                  : 'bg-surface-950/20 border-slate-800/40 text-slate-400'
              }`}
            >
              <div className="mt-0.5 relative z-10 bg-surface-900 rounded-full">
                {getStepIcon(st)}
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="text-xs font-semibold text-slate-100 flex items-center gap-1.5">
                    <StepIcon className="w-3.5 h-3.5 text-brand-400" />
                    {stage.title}
                  </h4>
                  <span className="text-[10px] font-mono text-slate-400 truncate max-w-[220px]" title={detail}>
                    {st === 'skipped' ? 'Skipped' : detail}
                  </span>
                </div>
                <p className="text-[11px] text-slate-400 mt-0.5">{stage.description}</p>
              </div>
            </div>
          );
        })}
      </div>

      {jobIsActive && (
        <p className="text-[11px] text-slate-400 font-mono text-center">
          Auto-polling active job status...
        </p>
      )}
    </Card>
  );
}
