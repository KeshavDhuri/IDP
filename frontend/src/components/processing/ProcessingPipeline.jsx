import React from 'react';
import { CheckCircle2, Clock, AlertCircle, Loader2, FileUp, Sparkles, Cpu, Layers, ShieldCheck, GitBranch } from 'lucide-react';
import { Card } from '../ui/Card';
import { Badge } from '../ui/Badge';

export function ProcessingPipeline({
  document,
  extraction,
  classification = null,
  workflow = null,
  fields = [],
  isProcessing = false,
  isClassifying = false,
  isExtracting = false,
}) {
  const hasClassification = Boolean(
    classification ||
      (document?.classification_confidence !== null && document?.classification_confidence !== undefined)
  );
  const classNeedsReview =
    classification?.needs_review ?? document?.classification_needs_review ?? false;
  const classType = (classification?.document_type || document?.document_type || 'unknown').toUpperCase();
  const classConf = classification?.confidence_score ?? document?.classification_confidence;

  const steps = [
    {
      id: 'upload',
      title: '1. Ingestion & Signature Validation',
      description: 'Magic bytes signature verified and safely stored',
      icon: FileUp,
      status: 'completed',
      detail: document ? `${document.mime_type} • ${document.stored_filename}` : 'Pending',
    },
    {
      id: 'text_extraction',
      title: '2. Full-Text OCR & Parsing',
      description: 'PyMuPDF native extraction with automatic Tesseract OCR fallback',
      icon: Cpu,
      status: isProcessing
        ? 'running'
        : extraction?.raw_text
        ? 'completed'
        : document?.status === 'failed'
        ? 'failed'
        : document?.status === 'completed'
        ? 'completed'
        : 'pending',
      detail: extraction?.extraction_method
        ? `Method: ${extraction.extraction_method} (${extraction.processing_time_ms || 0}ms)`
        : isProcessing
        ? 'Extracting text stream...'
        : 'Awaiting execution',
    },
    {
      id: 'classification',
      title: '3. Intelligent Document Classification',
      description: 'Explainable rule-based categorization across 8 document schemas',
      icon: Sparkles,
      status: isClassifying
        ? 'running'
        : hasClassification
        ? classNeedsReview
          ? 'failed'
          : 'completed'
        : 'pending',
      detail: isClassifying
        ? 'Running classifier...'
        : hasClassification
        ? `${classType} (${Math.round((classConf || 0) * 100)}%)${classNeedsReview ? ' • Review' : ''}`
        : 'Awaiting classification',
    },
    {
      id: 'structured_extraction',
      title: '4. Structured Entity Extraction',
      description: 'Deterministic extraction of contact, education, skills, and dates',
      icon: Layers,
      status: isExtracting
        ? 'running'
        : fields.length > 0
        ? 'completed'
        : 'pending',
      detail: fields.length > 0
        ? `${fields.length} structured fields extracted`
        : isExtracting
        ? 'Parsing entity regex models...'
        : 'Awaiting execution',
    },
    {
      id: 'validation',
      title: '5. Quality Assurance & Review Scoring',
      description: 'Deterministic validation rules and confidence verification',
      icon: ShieldCheck,
      status: fields.length > 0 ? 'completed' : 'pending',
      detail: fields.length > 0
        ? `${fields.filter(f => f.needs_review).length} flagged for review`
        : 'Pending field extraction',
    },
    {
      id: 'workflow',
      title: '6. Workflow Automation & Queue Routing',
      description: 'Rule-based routing to processing or human review queues',
      icon: GitBranch,
      status: workflow
        ? workflow.workflow_status === 'failed' || workflow.workflow_status === 'rejected'
          ? 'failed'
          : workflow.workflow_status === 'completed' || workflow.workflow_status === 'approved'
          ? 'completed'
          : workflow.workflow_status === 'awaiting_review'
          ? 'failed'
          : 'running'
        : 'pending',
      detail: workflow
        ? `${workflow.assigned_queue} (${workflow.workflow_status})`
        : 'Awaiting workflow execution',
    },
  ];

  const getStepIcon = (status) => {
    switch (status) {
      case 'completed':
        return <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />;
      case 'running':
        return <Loader2 className="w-5 h-5 text-brand-400 animate-spin shrink-0" />;
      case 'failed':
        return <AlertCircle className="w-5 h-5 text-rose-400 shrink-0" />;
      case 'pending':
      default:
        return <Clock className="w-5 h-5 text-slate-400 shrink-0" />;
    }
  };

  return (
    <Card className="space-y-4">
      <div className="flex items-center justify-between pb-2 border-b border-slate-800">
        <div>
          <h3 className="text-sm font-semibold text-white">Pipeline Execution Lifecycle</h3>
          <p className="text-xs text-slate-400">End-to-end multi-stage document intelligence progress</p>
        </div>
        <Badge
          variant={document?.status === 'completed' ? 'success' : document?.status === 'processing' ? 'warning' : 'default'}
          size="xs"
          dot
        >
          {document?.status?.toUpperCase() || 'UNKNOWN'}
        </Badge>
      </div>

      <div className="space-y-3 relative before:absolute before:left-4 before:top-4 before:bottom-4 before:w-0.5 before:bg-slate-800">
        {steps.map((step, idx) => {
          const StepIcon = step.icon;
          return (
            <div
              key={step.id}
              className={`relative flex items-start gap-4 p-3 rounded-xl border transition-all ${
                step.status === 'completed'
                  ? 'bg-surface-950/60 border-slate-800 text-slate-200'
                  : step.status === 'running'
                  ? 'bg-brand-500/5 border-brand-500/30 text-white'
                  : step.status === 'failed'
                  ? 'bg-rose-500/5 border-rose-500/30 text-rose-200'
                  : 'bg-surface-950/20 border-slate-800/40 text-slate-400'
              }`}
            >
              <div className="mt-0.5 relative z-10 bg-surface-900 rounded-full">
                {getStepIcon(step.status)}
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between gap-2">
                  <h4 className="text-xs font-semibold text-slate-100 flex items-center gap-1.5">
                    <StepIcon className="w-3.5 h-3.5 text-brand-400" />
                    {step.title}
                  </h4>
                  <span className="text-[10px] font-mono text-slate-400">{step.detail}</span>
                </div>
                <p className="text-[11px] text-slate-400 mt-0.5">{step.description}</p>
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}
