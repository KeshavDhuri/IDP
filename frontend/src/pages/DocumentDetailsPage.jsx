import React, { useState, useEffect, useRef } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import {
  FileText,
  Cpu,
  Layers,
  ArrowLeft,
  RefreshCw,
  Download,
  AlertCircle,
  Eye,
  Pencil,
  Archive,
  ArchiveRestore,
  Trash2,
  Tags,
  ChevronDown,
  GitBranch,
  X,
} from 'lucide-react';
import { documentsApi, workflowsApi, systemApi, jobsApi } from '../services/api';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Input } from '../components/ui/Input';
import { Modal } from '../components/ui/Modal';
import { Tabs } from '../components/ui/Tabs';
import { ActionMenu } from '../components/ui/ActionMenu';
import { Stepper } from '../components/ui/Stepper';
import { FadeContent } from '../components/ui/FadeContent';
import { Skeleton, SkeletonCard, SkeletonText } from '../components/ui/Skeleton';
import { extractApiErrorMessage } from '../utils/errorMessage';
import { ProcessingPipeline, derivePipelineStages } from '../components/processing/ProcessingPipeline';
import { RawTextViewer } from '../components/processing/RawTextViewer';
import { ExtractionPanel } from '../components/extraction/ExtractionPanel';
import { DocumentPreview } from '../components/documents/DocumentPreview';
import { ClassificationPanel } from '../components/classification/ClassificationPanel';
import { DocumentTypeBadge } from '../components/classification/DocumentTypeBadge';
import { ConfidenceIndicator } from '../components/extraction/ConfidenceIndicator';
import { WorkflowPanel } from '../components/workflows/WorkflowPanel';
import { WorkflowStatusBadge } from '../components/workflows/WorkflowBadge';
import { ExportDialog } from '../components/exports/ExportDialog';
import { useToast } from '../context/ToastContext';

const LEFT_PANE_VIEWS = [
  { id: 'preview', label: 'Document Canvas', icon: Eye },
  { id: 'raw_text', label: 'Raw OCR Text', icon: FileText },
  { id: 'pipeline', label: 'Pipeline & Specs', icon: Cpu },
];

export function DocumentDetailsPage() {
  const { id } = useParams();
  const documentId = parseInt(id, 10);

  const [document, setDocument] = useState(null);
  const [extraction, setExtraction] = useState(null);
  const [classification, setClassification] = useState(null);
  const [workflow, setWorkflow] = useState(null);
  const [workflowHistory, setWorkflowHistory] = useState([]);
  const [latestJob, setLatestJob] = useState(null);
  const [jobHistory, setJobHistory] = useState([]);
  const [fields, setFields] = useState([]);
  const [aiStatus, setAiStatus] = useState({
    enabled: false,
    provider: 'null',
    provider_available: false,
    default_mode: 'rule_based',
  });
  const [extractionMode, setExtractionMode] = useState('rule_based');
  const [activeTab, setActiveTab] = useState('fields'); // mobile/tablet tabs
  const [leftView, setLeftView] = useState('preview'); // desktop left pane: 'preview' | 'raw_text' | 'pipeline'
  const [selectedStageId, setSelectedStageId] = useState(null);
  const leftTabRefs = useRef([]);

  const [isLoading, setIsLoading] = useState(true);
  const [isProcessing, setIsProcessing] = useState(false);
  const [isJobActionLoading, setIsJobActionLoading] = useState(false);
  const [isClassifying, setIsClassifying] = useState(false);
  const [isExecutingWorkflow, setIsExecutingWorkflow] = useState(false);
  const [isExtracting, setIsExtracting] = useState(false);
  const [isManaging, setIsManaging] = useState(false);
  const [renameModalOpen, setRenameModalOpen] = useState(false);
  const [renameInput, setRenameInput] = useState('');
  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [exportModalOpen, setExportModalOpen] = useState(false);

  const toast = useToast();
  const navigate = useNavigate();

  const loadDocumentData = async () => {
    if (!documentId) return;
    setIsLoading(true);

    try {
      // 0. Load backend AI capability status safely (non-fatal)
      try {
        const sysData = await systemApi.getStatus();
        if (sysData?.ai) {
          setAiStatus(sysData.ai);
          const aiReady = Boolean(sysData.ai.enabled && sysData.ai.provider_available);
          setExtractionMode((prev) => {
            if (!aiReady) return 'rule_based';
            return prev === 'rule_based' ? sysData.ai.default_mode || 'hybrid' : prev;
          });
        }
      } catch (statusErr) {
        // Default safely to rule-based when status unavailable
      }

      // 1. Load document metadata
      const docData = await documentsApi.get(documentId);
      setDocument(docData);

      // 2. If completed, load raw extraction, classification, and structured fields
      if (docData.status === 'completed') {
        try {
          const extData = await documentsApi.getExtraction(documentId);
          setExtraction(extData);
        } catch (extErr) {
          console.log('No raw extraction found yet:', extErr);
          setExtraction(null);
        }

        // 3. Load latest classification result
        try {
          const clsData = await documentsApi.getClassification(documentId);
          setClassification(clsData);
        } catch (clsErr) {
          setClassification(null);
        }

        // 4. Load structured fields
        try {
          const fieldsData = await documentsApi.getFields(documentId);
          setFields(fieldsData.fields || []);
        } catch (fieldErr) {
          console.log('No structured fields extracted yet:', fieldErr);
          setFields([]);
        }
      } else {
        setExtraction(null);
        setClassification(null);
        setFields([]);
      }

      // 5. Load workflow & history regardless of OCR state (supports pending/failed workflows)
      try {
        const wfData = await workflowsApi.get(documentId);
        setWorkflow(wfData);
        try {
          const histData = await workflowsApi.getHistory(documentId);
          setWorkflowHistory(histData.history || []);
        } catch (histErr) {
          setWorkflowHistory([]);
        }
      } catch (wfErr) {
        setWorkflow(null);
        setWorkflowHistory([]);
      }

      // 6. Load latest background processing job & stage history
      try {
        const jobsData = await jobsApi.listForDocument(documentId);
        const topJob = jobsData?.jobs?.[0] || null;
        setLatestJob(topJob);
        if (topJob) {
          const histRes = await jobsApi.getHistory(topJob.id).catch(() => ({ history: [] }));
          setJobHistory(histRes.history || []);
        } else {
          setJobHistory([]);
        }
      } catch (jobErr) {
        setLatestJob(null);
        setJobHistory([]);
      }
    } catch (err) {
      toast.error(extractApiErrorMessage(err, 'Failed to load document details.'));
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadDocumentData();
  }, [documentId]);

  const isJobActive = Boolean(
    latestJob && ['queued', 'running', 'retry_scheduled', 'cancelling'].includes(latestJob.status)
  );

  useEffect(() => {
    if (!isJobActive || !latestJob?.id) return undefined;
    const intervalId = setInterval(async () => {
      try {
        const [jobData, histData] = await Promise.all([
          jobsApi.get(latestJob.id),
          jobsApi.getHistory(latestJob.id).catch(() => ({ history: [] })),
        ]);
        setLatestJob(jobData);
        setJobHistory(histData.history || []);
        if (['succeeded', 'failed', 'cancelled'].includes(jobData.status)) {
          await loadDocumentData();
          if (jobData.status === 'succeeded') {
            toast.success(
              `Processing job #${jobData.id} succeeded (${jobData.executed_extraction_mode || jobData.requested_extraction_mode}).`
            );
          } else if (jobData.status === 'failed') {
            toast.error(jobData.error_message || `Processing job #${jobData.id} failed.`);
          } else if (jobData.status === 'cancelled') {
            toast.info(`Processing job #${jobData.id} cancelled.`);
          }
        }
      } catch (pollErr) {
        // Ignore transient poll errors; next interval retries
      }
    }, 2000);
    return () => clearInterval(intervalId);
  }, [isJobActive, latestJob?.id]);

  const handleStartPipelineJob = async (forceReprocess = false) => {
    setIsProcessing(true);
    try {
      const job = await jobsApi.submitForDocument(documentId, {
        extraction_mode: extractionMode,
        force_reprocess: forceReprocess,
      });
      setLatestJob(job);
      setJobHistory([]);
      toast.success(`Background processing job #${job.id} queued (${job.requested_extraction_mode}).`);
      setActiveTab('pipeline');
      setLeftView('pipeline');
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Could not submit processing job.');
      toast.error(msg);
    } finally {
      setIsProcessing(false);
    }
  };

  const handleCancelJob = async (jobId) => {
    setIsJobActionLoading(true);
    try {
      const updated = await jobsApi.cancel(jobId);
      setLatestJob(updated);
      toast.info(
        updated.status === 'cancelled'
          ? `Job #${jobId} cancelled.`
          : `Cancellation requested for job #${jobId}.`
      );
      await loadDocumentData();
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Could not cancel job.');
      toast.error(msg);
    } finally {
      setIsJobActionLoading(false);
    }
  };

  const handleRetryJob = async (jobId) => {
    setIsJobActionLoading(true);
    try {
      const retried = await jobsApi.retry(jobId);
      setLatestJob(retried);
      toast.success(`Job #${jobId} re-queued for execution.`);
      setActiveTab('pipeline');
      setLeftView('pipeline');
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Could not retry job.');
      toast.error(msg);
    } finally {
      setIsJobActionLoading(false);
    }
  };

  const handleClassify = async (force = false) => {
    setIsClassifying(true);
    try {
      const clsRes = await documentsApi.classify(documentId, force);
      if (clsRes.needs_review) {
        toast.warning(
          `Classified as ${clsRes.document_type.replace(/_/g, ' ')} (${Math.round(clsRes.confidence_score * 100)}%) — review recommended.`
        );
      } else {
        toast.success(
          `Classified as ${clsRes.document_type.replace(/_/g, ' ')} (${Math.round(clsRes.confidence_score * 100)}%).`
        );
      }
      await loadDocumentData();
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Classification failed.');
      toast.error(msg);
    } finally {
      setIsClassifying(false);
    }
  };

  const handleExecuteWorkflow = async (force = false) => {
    setIsExecutingWorkflow(true);
    try {
      const wfRes = await workflowsApi.execute(documentId, force);
      toast.success(`Workflow routed to "${wfRes.assigned_queue}" (${wfRes.workflow_status}).`);
      await loadDocumentData();
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Workflow execution failed.');
      toast.error(msg);
    } finally {
      setIsExecutingWorkflow(false);
    }
  };

  const handleExtract = async (modeOverride = null) => {
    setIsExtracting(true);
    const chosenMode = typeof modeOverride === 'string' ? modeOverride : extractionMode;
    try {
      const res = await documentsApi.extractFields(documentId, null, chosenMode);
      const modeLabel = res.executed_mode ? ` via ${res.executed_mode.replace(/_/g, ' ')}` : '';
      toast.success(
        `Extracted ${res.fields_extracted} structured fields${modeLabel} in ${res.processing_time_ms}ms.`
      );
      if (Array.isArray(res.warnings) && res.warnings.length > 0) {
        toast.warning(res.warnings[0]);
      }
      await loadDocumentData();
      setActiveTab('fields');
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Structured extraction failed.');
      toast.error(msg);
    } finally {
      setIsExtracting(false);
    }
  };

  const handleRenameSubmit = async (e) => {
    e.preventDefault();
    if (!renameInput.trim()) return;
    setIsManaging(true);
    try {
      await documentsApi.rename(documentId, renameInput.trim());
      toast.success('Document display name updated.');
      setRenameModalOpen(false);
      await loadDocumentData();
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Rename failed.');
      toast.error(msg);
    } finally {
      setIsManaging(false);
    }
  };

  const handleToggleArchive = async () => {
    if (!document) return;
    setIsManaging(true);
    try {
      if (document.is_archived) {
        await documentsApi.restore(documentId);
        toast.success('Document restored to active repository.');
      } else {
        await documentsApi.archive(documentId);
        toast.info('Document archived.');
      }
      await loadDocumentData();
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Archive action failed.');
      toast.error(msg);
    } finally {
      setIsManaging(false);
    }
  };

  const handlePermanentDelete = async () => {
    setIsManaging(true);
    try {
      const res = await documentsApi.remove(documentId);
      toast.success(res.message || 'Document permanently deleted.');
      setDeleteModalOpen(false);
      navigate('/documents');
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Delete failed.');
      toast.error(msg);
    } finally {
      setIsManaging(false);
    }
  };

  if (isLoading && !document) {
    return (
      <div className="space-y-4">
        <div className="flex items-center justify-between gap-4 pb-3 border-b border-edge">
          <div className="flex items-center gap-3 flex-1">
            <Skeleton className="w-9 h-9 rounded-md shrink-0" />
            <div className="space-y-2 flex-1 max-w-md">
              <Skeleton className="h-5 w-2/3" />
              <Skeleton className="h-3.5 w-1/2" />
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Skeleton className="h-8 w-28" />
            <Skeleton className="h-8 w-24" />
          </div>
        </div>
        <Skeleton className="h-11 w-full rounded-md" />
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <SkeletonCard className="lg:col-span-6 h-[420px]" />
          <div className="lg:col-span-6 space-y-4">
            <SkeletonCard />
            <SkeletonText lines={5} />
          </div>
        </div>
      </div>
    );
  }

  if (!document) {
    return (
      <div className="bg-panel border border-edge rounded-lg p-10 text-center space-y-3 max-w-md mx-auto my-8">
        <AlertCircle className="w-8 h-8 text-status-danger mx-auto" aria-hidden="true" />
        <h1 className="font-serif text-lg font-semibold text-ink">Document Not Found</h1>
        <p className="text-xs text-ink-muted">
          Document #{documentId} does not exist or you do not have permission to view it.
        </p>
        <Button size="sm" variant="outline" onClick={() => navigate('/documents')}>
          Return to Repository
        </Button>
      </div>
    );
  }

  const effectiveName = document.effective_name || document.display_name || document.filename;
  const activeDocType = classification?.document_type || document.document_type;
  const activeConfidence = classification?.confidence_score ?? document.classification_confidence;
  const reviewCount = fields.filter((f) => f.needs_review).length;

  const pipelineStages = derivePipelineStages({
    document,
    extraction,
    classification,
    workflow,
    fields,
    job: latestJob,
    jobHistory,
    isProcessing,
    isClassifying,
    isExtracting,
  });

  const inspectedStage = selectedStageId
    ? pipelineStages.find((s) => s.id === selectedStageId) || null
    : null;

  const handleSelectStepperStage = (step) => {
    setSelectedStageId((prev) => (prev === step.id ? null : step.id));
  };

  const handleLeftTabKeyDown = (e, index) => {
    let nextIdx = null;
    if (e.key === 'ArrowRight') nextIdx = (index + 1) % LEFT_PANE_VIEWS.length;
    else if (e.key === 'ArrowLeft') nextIdx = (index - 1 + LEFT_PANE_VIEWS.length) % LEFT_PANE_VIEWS.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = LEFT_PANE_VIEWS.length - 1;
    if (nextIdx !== null) {
      e.preventDefault();
      const target = LEFT_PANE_VIEWS[nextIdx];
      setLeftView(target.id);
      leftTabRefs.current[nextIdx]?.focus();
    }
  };

  // Consolidated overflow menu items preserving every secondary & lifecycle action
  const overflowActions = [];

  if (!isJobActive && !document.is_archived && document.status === 'completed') {
    if (fields.length > 0) {
      overflowActions.push({
        id: 'reextract',
        label: isExtracting ? 'Extracting...' : 'Re-extract Fields',
        icon: <Layers className="w-3.5 h-3.5" />,
        disabled: isExtracting,
        onClick: () => handleExtract(),
      });
    }
    overflowActions.push({
      id: 'classify',
      label: classification
        ? isClassifying
          ? 'Classifying...'
          : 'Re-classify'
        : isClassifying
          ? 'Classifying...'
          : 'Classify Document',
      icon: <Tags className="w-3.5 h-3.5" />,
      disabled: isClassifying,
      onClick: () => handleClassify(false),
    });
  }

  overflowActions.push(
    {
      id: 'export',
      label: 'Export Data',
      icon: <Download className="w-3.5 h-3.5" />,
      disabled: isJobActive,
      onClick: () => setExportModalOpen(true),
    },
    {
      id: 'rename',
      label: 'Rename',
      icon: <Pencil className="w-3.5 h-3.5" />,
      disabled: isManaging,
      onClick: () => {
        setRenameInput(effectiveName || '');
        setRenameModalOpen(true);
      },
    },
    {
      id: 'archive',
      label: document.is_archived ? 'Restore' : 'Archive',
      icon: document.is_archived ? (
        <ArchiveRestore className="w-3.5 h-3.5 text-status-success" />
      ) : (
        <Archive className="w-3.5 h-3.5" />
      ),
      disabled: isJobActive || isManaging,
      onClick: handleToggleArchive,
    },
    {
      id: 'refresh',
      label: 'Refresh',
      icon: <RefreshCw className="w-3.5 h-3.5" />,
      onClick: loadDocumentData,
    },
    { divider: true },
    {
      id: 'delete',
      label: 'Delete Permanently',
      icon: <Trash2 className="w-3.5 h-3.5" />,
      variant: 'danger',
      disabled: isJobActive || isManaging,
      onClick: () => setDeleteModalOpen(true),
    }
  );

  const mobileTabs = [
    {
      id: 'fields',
      label: 'Fields',
      icon: <Layers className="w-3.5 h-3.5" />,
      badge: reviewCount > 0 ? `${reviewCount} Review` : fields.length,
    },
    { id: 'preview', label: 'Canvas', icon: <Eye className="w-3.5 h-3.5" /> },
    { id: 'raw_text', label: 'Raw Text', icon: <FileText className="w-3.5 h-3.5" /> },
    { id: 'review_routing', label: 'Classify & Route', icon: <GitBranch className="w-3.5 h-3.5" /> },
    { id: 'pipeline', label: 'Pipeline', icon: <Cpu className="w-3.5 h-3.5" /> },
  ];

  const fileSpecsSection = (
    <section className="bg-panel border border-edge rounded-lg overflow-hidden">
      <div className="px-4 py-2.5 border-b border-edge bg-subtle">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-ink-muted">
          File Specifications
        </h2>
      </div>
      <div className="px-4 py-2 text-xs divide-y divide-edge">
        <div className="flex justify-between gap-3 py-2">
          <span className="text-ink-muted">Stored Name</span>
          <span
            className="font-mono text-ink text-[11px] truncate max-w-[200px]"
            title={document.stored_filename}
          >
            {document.stored_filename}
          </span>
        </div>
        <div className="flex justify-between gap-3 py-2">
          <span className="text-ink-muted">MIME Type</span>
          <span className="font-mono text-ink text-[11px]">{document.mime_type}</span>
        </div>
        <div className="flex justify-between gap-3 py-2 items-center">
          <span className="text-ink-muted">Classification</span>
          <DocumentTypeBadge documentType={activeDocType} size="xs" />
        </div>
        <div className="flex justify-between gap-3 py-2 items-center">
          <span className="text-ink-muted">Class Confidence</span>
          <ConfidenceIndicator score={activeConfidence} />
        </div>
        <div className="flex justify-between gap-3 py-2">
          <span className="text-ink-muted">Extraction Method</span>
          <span className="font-mono text-accent-secondary text-[11px]">
            {extraction?.extraction_method || 'None'}
          </span>
        </div>
        <div className="flex justify-between gap-3 py-2">
          <span className="text-ink-muted">Processing Time</span>
          <span className="font-mono text-ink text-[11px] tabular-nums">
            {extraction?.processing_time_ms ? `${extraction.processing_time_ms} ms` : 'N/A'}
          </span>
        </div>
      </div>
    </section>
  );

  return (
    <FadeContent className="space-y-4">
      {/* Compact Editorial Header Strip */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 pb-3 border-b border-edge">
        <div className="flex items-start sm:items-center gap-3 min-w-0">
          <Link
            to="/documents"
            aria-label="Back to Document Repository"
            title="Back to Document Repository"
            className="inline-flex items-center justify-center min-w-[36px] min-h-[36px] rounded-md border border-edge-strong/70 bg-panel text-ink-secondary hover:text-ink hover:bg-hover transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary shrink-0"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
          </Link>

          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1
                className="font-serif text-lg sm:text-xl font-semibold text-ink tracking-tight truncate max-w-[220px] sm:max-w-md"
                title={effectiveName}
              >
                {effectiveName}
              </h1>
              <span className="text-xs font-mono text-ink-muted tabular-nums">#{document.id}</span>
              {document.is_archived && <Badge variant="default" size="xs">Archived</Badge>}
              <Badge
                variant={
                  document.status === 'completed'
                    ? 'success'
                    : document.status === 'failed'
                      ? 'danger'
                      : 'warning'
                }
                size="xs"
                dot
              >
                {document.status}
              </Badge>
              <DocumentTypeBadge documentType={activeDocType} size="xs" />
              {workflow && <WorkflowStatusBadge status={workflow.workflow_status} size="xs" />}
            </div>

            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-ink-muted font-mono tabular-nums">
              <span>{(document.file_size / 1024).toFixed(1)} KB</span>
              <span aria-hidden="true">·</span>
              <span>Ingested {new Date(document.created_at).toLocaleString()}</span>
              {activeConfidence !== null && activeConfidence !== undefined && (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="inline-flex items-center gap-1.5 font-sans">
                    <span>Class Conf:</span>
                    <ConfidenceIndicator score={activeConfidence} />
                  </span>
                </>
              )}
            </div>
          </div>
        </div>

        {/* Consolidated Header Actions (max 2 primary buttons + Actions overflow) */}
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {isJobActive ? (
            <Button
              size="sm"
              variant="outline"
              isLoading={isJobActionLoading}
              onClick={() => handleCancelJob(latestJob.id)}
              leftIcon={<RefreshCw className="w-3.5 h-3.5 animate-spin text-accent" />}
            >
              Job #{latestJob.id}: {latestJob.progress_percentage}% (Cancel)
            </Button>
          ) : (
            <>
              {!document.is_archived && (document.status === 'uploaded' || document.status === 'failed') && (
                <Button
                  size="sm"
                  variant="primary"
                  isLoading={isProcessing}
                  onClick={() => handleStartPipelineJob(document.status === 'failed')}
                  leftIcon={<Cpu className="w-4 h-4" />}
                >
                  Start Automated Processing
                </Button>
              )}

              {!document.is_archived && document.status === 'completed' && (
                <>
                  <Button
                    size="sm"
                    variant="outline"
                    isLoading={isProcessing}
                    onClick={() => handleStartPipelineJob(true)}
                    leftIcon={<Cpu className="w-3.5 h-3.5 text-accent" />}
                  >
                    Run Unified Job
                  </Button>
                  {fields.length === 0 ? (
                    <Button
                      size="sm"
                      variant="primary"
                      isLoading={isExtracting}
                      onClick={() => handleExtract()}
                      leftIcon={<Layers className="w-3.5 h-3.5" />}
                    >
                      Extract Fields
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      variant="primary"
                      onClick={() => setExportModalOpen(true)}
                      leftIcon={<Download className="w-3.5 h-3.5" />}
                    >
                      Export
                    </Button>
                  )}
                </>
              )}
            </>
          )}

          <ActionMenu
            triggerLabel="Document actions"
            align="right"
            items={overflowActions}
            trigger={
              <span className="inline-flex items-center gap-1.5 text-xs font-medium px-1.5">
                <span>Actions</span>
                <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
              </span>
            }
          />
        </div>
      </div>

      {/* Interactive 6-Stage Pipeline Stepper */}
      <div className="space-y-2">
        <Stepper
          steps={pipelineStages.map((s) => ({
            id: s.id,
            label: s.label,
            status: s.status === 'skipped' ? 'completed' : s.status,
          }))}
          activeStepId={selectedStageId}
          onSelectStep={handleSelectStepperStage}
          ariaLabel="Document processing pipeline stages"
        />

        {inspectedStage && (
          <div className="bg-panel border border-edge rounded-md px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <span className="font-semibold text-ink">{inspectedStage.title}</span>
              <Badge
                variant={
                  inspectedStage.status === 'failed'
                    ? 'danger'
                    : inspectedStage.status === 'completed'
                      ? 'success'
                      : inspectedStage.status === 'running'
                        ? 'info'
                        : 'default'
                }
                size="xs"
              >
                {inspectedStage.status}
              </Badge>
              <span className="text-ink-secondary font-mono text-[11px] truncate max-w-md" title={inspectedStage.detail}>
                {inspectedStage.detail}
              </span>
            </div>
            <div className="flex items-center gap-2">
              {latestJob && ['failed', 'cancelled'].includes(latestJob.status) && (
                <Button
                  size="xs"
                  variant="primary"
                  isLoading={isJobActionLoading}
                  onClick={() => handleRetryJob(latestJob.id)}
                >
                  Retry Job
                </Button>
              )}
              <Button
                size="xs"
                variant="ghost"
                onClick={() => {
                  setLeftView('pipeline');
                  setActiveTab('pipeline');
                }}
              >
                Open Pipeline
              </Button>
              <button
                type="button"
                aria-label="Dismiss stage details"
                onClick={() => setSelectedStageId(null)}
                className="p-1 rounded-md text-ink-muted hover:text-ink hover:bg-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary"
              >
                <X className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Desktop Full-Height Independent Split-Pane Workspace (lg+) */}
      <div className="hidden lg:grid lg:grid-cols-12 lg:gap-4 lg:h-[calc(100vh-250px)] lg:min-h-[480px]">
        {/* Left Pane: Persistent Source Canvas / Raw OCR / Pipeline & Specs */}
        <section
          aria-label="Source inspection pane"
          data-testid="review-left-pane"
          className="lg:col-span-6 h-full min-h-0 flex flex-col bg-panel border border-edge rounded-lg overflow-hidden"
        >
          <div
            role="tablist"
            aria-label="Source inspection views"
            className="px-3 py-2 border-b border-edge bg-subtle flex items-center gap-1 shrink-0 overflow-x-auto"
          >
            {LEFT_PANE_VIEWS.map((view, index) => {
              const Icon = view.icon;
              const isSelected = leftView === view.id;
              return (
                <button
                  key={view.id}
                  ref={(el) => {
                    leftTabRefs.current[index] = el;
                  }}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  tabIndex={isSelected ? 0 : -1}
                  onClick={() => setLeftView(view.id)}
                  onKeyDown={(e) => handleLeftTabKeyDown(e, index)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium whitespace-nowrap transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary ${
                    isSelected
                      ? 'bg-panel text-ink border border-edge font-semibold'
                      : 'text-ink-muted hover:text-ink hover:bg-hover border border-transparent'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>{view.label}</span>
                </button>
              );
            })}
          </div>

          <div
            data-testid="review-left-scroll"
            className="flex-1 min-h-0 overflow-y-auto p-3"
          >
            {leftView === 'preview' && (
              <DocumentPreview
                documentId={document.id}
                filename={document.filename}
                mimeType={document.mime_type}
                className="h-full"
              />
            )}

            {leftView === 'raw_text' && (
              <RawTextViewer
                rawText={extraction?.raw_text || ''}
                extractionMethod={extraction?.extraction_method}
                processingTimeMs={extraction?.processing_time_ms}
                className="h-full"
              />
            )}

            {leftView === 'pipeline' && (
              <div className="space-y-4">
                {fileSpecsSection}
                <ProcessingPipeline
                  document={document}
                  extraction={extraction}
                  classification={classification}
                  workflow={workflow}
                  fields={fields}
                  job={latestJob}
                  jobHistory={jobHistory}
                  onRetryJob={handleRetryJob}
                  onCancelJob={handleCancelJob}
                  isJobActionLoading={isJobActionLoading}
                  isProcessing={isProcessing}
                  isClassifying={isClassifying}
                  isExtracting={isExtracting}
                  selectedStageId={selectedStageId}
                />
              </div>
            )}
          </div>
        </section>

        {/* Right Pane: Structured Fields + Classification Override + Workflow Approval */}
        <section
          aria-label="Extraction and review pane"
          data-testid="review-right-pane"
          className="lg:col-span-6 h-full min-h-0 overflow-y-auto pr-1 space-y-4"
        >
          <ExtractionPanel
            fields={fields}
            documentId={document.id}
            documentType={activeDocType}
            onExtract={(modeArg) => handleExtract(modeArg)}
            onFieldUpdated={loadDocumentData}
            isExtracting={isExtracting}
            extractionMode={extractionMode}
            onExtractionModeChange={setExtractionMode}
            aiStatus={aiStatus}
          />

          <ClassificationPanel
            document={document}
            classification={classification}
            onClassify={handleClassify}
            onClassificationUpdated={loadDocumentData}
            isClassifying={isClassifying}
          />

          <WorkflowPanel
            document={document}
            workflow={workflow}
            history={workflowHistory}
            onExecuteWorkflow={handleExecuteWorkflow}
            onWorkflowUpdated={loadDocumentData}
            isExecuting={isExecutingWorkflow}
          />
        </section>
      </div>

      {/* Tablet & Mobile Review Tabs (<lg) */}
      <div className="lg:hidden space-y-4 min-w-0">
        <Tabs
          tabs={mobileTabs}
          activeTab={activeTab}
          onChange={setActiveTab}
          ariaLabel="Document review sections"
        />

        {activeTab === 'fields' && (
          <ExtractionPanel
            fields={fields}
            documentId={document.id}
            documentType={activeDocType}
            onExtract={(modeArg) => handleExtract(modeArg)}
            onFieldUpdated={loadDocumentData}
            isExtracting={isExtracting}
            extractionMode={extractionMode}
            onExtractionModeChange={setExtractionMode}
            aiStatus={aiStatus}
          />
        )}

        {activeTab === 'preview' && (
          <DocumentPreview
            documentId={document.id}
            filename={document.filename}
            mimeType={document.mime_type}
          />
        )}

        {activeTab === 'raw_text' && (
          <RawTextViewer
            rawText={extraction?.raw_text || ''}
            extractionMethod={extraction?.extraction_method}
            processingTimeMs={extraction?.processing_time_ms}
          />
        )}

        {activeTab === 'review_routing' && (
          <div className="space-y-4">
            <ClassificationPanel
              document={document}
              classification={classification}
              onClassify={handleClassify}
              onClassificationUpdated={loadDocumentData}
              isClassifying={isClassifying}
            />
            <WorkflowPanel
              document={document}
              workflow={workflow}
              history={workflowHistory}
              onExecuteWorkflow={handleExecuteWorkflow}
              onWorkflowUpdated={loadDocumentData}
              isExecuting={isExecutingWorkflow}
            />
          </div>
        )}

        {activeTab === 'pipeline' && (
          <div className="space-y-4">
            {fileSpecsSection}
            <ProcessingPipeline
              document={document}
              extraction={extraction}
              classification={classification}
              workflow={workflow}
              fields={fields}
              job={latestJob}
              jobHistory={jobHistory}
              onRetryJob={handleRetryJob}
              onCancelJob={handleCancelJob}
              isJobActionLoading={isJobActionLoading}
              isProcessing={isProcessing}
              isClassifying={isClassifying}
              isExtracting={isExtracting}
              selectedStageId={selectedStageId}
            />
          </div>
        )}
      </div>

      {/* Rename Modal */}
      <Modal
        isOpen={renameModalOpen}
        onClose={() => setRenameModalOpen(false)}
        title="Rename Document Display Name"
        description={`Original file: ${document.filename}`}
        maxWidth="max-w-md"
      >
        <form onSubmit={handleRenameSubmit} className="space-y-4">
          <Input
            label="Display Name"
            value={renameInput}
            onChange={(e) => setRenameInput(e.target.value)}
            maxLength={255}
            required
          />
          <div className="flex justify-end gap-2">
            <Button type="button" size="sm" variant="ghost" onClick={() => setRenameModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" variant="primary" isLoading={isManaging}>
              Save Name
            </Button>
          </div>
        </form>
      </Modal>

      {/* Permanent Delete Modal */}
      <Modal
        isOpen={deleteModalOpen}
        onClose={() => setDeleteModalOpen(false)}
        title="Permanently Delete Document"
        description="Removes the document, extracted text/fields, workflows, job logs, and stored physical file."
        maxWidth="max-w-md"
      >
        <div className="space-y-4 text-xs text-ink-secondary">
          <p>
            Confirm permanent deletion of{' '}
            <strong className="text-ink">{effectiveName}</strong>{' '}
            (#{document.id})?
          </p>
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="ghost" onClick={() => setDeleteModalOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              variant="danger"
              isLoading={isManaging}
              onClick={handlePermanentDelete}
            >
              Delete Permanently
            </Button>
          </div>
        </div>
      </Modal>

      {/* Single Document Structured Data Export Dialog */}
      <ExportDialog
        isOpen={exportModalOpen}
        onClose={() => setExportModalOpen(false)}
        initialScope="single"
        documentId={document.id}
        documentName={effectiveName}
        availableFields={fields.map((f) => f.field_name)}
        hasUnreviewedWarning={
          Boolean(classification?.needs_review) ||
          fields.some((f) => f.needs_review) ||
          workflow?.workflow_status !== 'approved'
        }
        reprocessReviewRequired={Boolean(workflow?.workflow_metadata?.review_required_after_reprocess)}
      />
    </FadeContent>
  );
}
