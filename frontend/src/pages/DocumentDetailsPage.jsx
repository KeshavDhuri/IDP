import React, { useState, useEffect } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import {
  FileText,
  Cpu,
  Layers,
  ArrowLeft,
  RefreshCw,
  Clock,
  Sparkles,
  ShieldCheck,
  Download,
  AlertCircle,
  Eye,
  Pencil,
  Archive,
  ArchiveRestore,
  Trash2,
} from 'lucide-react';
import { documentsApi, workflowsApi, systemApi, jobsApi } from '../services/api';
import { Card, CardHeader, CardTitle, CardDescription } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Input } from '../components/ui/Input';
import { Modal } from '../components/ui/Modal';
import { Tabs } from '../components/ui/Tabs';
import { ProcessingPipeline } from '../components/processing/ProcessingPipeline';
import { RawTextViewer } from '../components/processing/RawTextViewer';
import { ExtractionPanel } from '../components/extraction/ExtractionPanel';
import { DocumentPreview } from '../components/documents/DocumentPreview';
import { ClassificationPanel } from '../components/classification/ClassificationPanel';
import { DocumentTypeBadge } from '../components/classification/DocumentTypeBadge';
import { ConfidenceIndicator } from '../components/extraction/ConfidenceIndicator';
import { WorkflowPanel } from '../components/workflows/WorkflowPanel';
import { WorkflowStatusBadge, WorkflowQueueBadge } from '../components/workflows/WorkflowBadge';
import { ExportDialog } from '../components/exports/ExportDialog';
import { useToast } from '../context/ToastContext';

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
  const [activeTab, setActiveTab] = useState('fields'); // 'fields' | 'preview' | 'raw_text' | 'pipeline'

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
      toast.error('Failed to load document details.');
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
    } catch (err) {
      const msg =
        err.response?.data?.error?.message ||
        err.response?.data?.message ||
        err.message ||
        'Could not submit processing job.';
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
      const msg = err.response?.data?.error?.message || err.message || 'Could not cancel job.';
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
    } catch (err) {
      const msg = err.response?.data?.error?.message || err.message || 'Could not retry job.';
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
      const msg = err.response?.data?.message || err.message || 'Classification failed.';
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
      const msg = err.response?.data?.error?.message || err.response?.data?.message || err.message || 'Workflow execution failed.';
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
      const msg =
        err.response?.data?.error?.message ||
        err.response?.data?.message ||
        err.message ||
        'Structured extraction failed.';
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
      const msg = err.response?.data?.error?.message || err.message || 'Rename failed.';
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
      const msg = err.response?.data?.error?.message || err.message || 'Archive action failed.';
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
      const msg = err.response?.data?.error?.message || err.message || 'Delete failed.';
      toast.error(msg);
    } finally {
      setIsManaging(false);
    }
  };

  if (isLoading && !document) {
    return (
      <div className="p-16 text-center text-slate-400 text-xs space-y-3">
        <RefreshCw className="w-8 h-8 animate-spin mx-auto text-brand-400" />
        <p>Loading document intelligence workspace #{documentId}...</p>
      </div>
    );
  }

  if (!document) {
    return (
      <div className="p-12 text-center space-y-4">
        <AlertCircle className="w-8 h-8 text-rose-400 mx-auto" />
        <h3 className="text-base font-semibold text-white">Document Not Found</h3>
        <p className="text-xs text-slate-400">The document #{documentId} does not exist or you do not have permission.</p>
        <Link to="/documents">
          <Button size="sm" variant="outline">Return to Repository</Button>
        </Link>
      </div>
    );
  }

  const reviewCount = fields.filter((f) => f.needs_review).length;

  const tabs = [
    { id: 'fields', label: 'Structured Fields & Review', icon: <Layers className="w-3.5 h-3.5" />, badge: reviewCount > 0 ? `${reviewCount} Review` : fields.length },
    { id: 'preview', label: 'Document Canvas', icon: <Eye className="w-3.5 h-3.5" /> },
    { id: 'raw_text', label: 'Raw Extracted Text', icon: <FileText className="w-3.5 h-3.5" /> },
    { id: 'pipeline', label: 'Processing Lifecycle', icon: <Cpu className="w-3.5 h-3.5" /> },
  ];

  return (
    <div className="space-y-6">
      {/* Top Header & Breadcrumbs */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 pb-2 border-b border-slate-800">
        <div className="flex items-center gap-3">
          <Link to="/documents">
            <Button size="xs" variant="ghost" className="p-2">
              <ArrowLeft className="w-4 h-4" />
            </Button>
          </Link>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base sm:text-lg font-bold text-white tracking-tight truncate max-w-sm sm:max-w-md">
                {document.effective_name || document.display_name || document.filename}
              </h2>
              <Badge variant="brand" size="xs">#{document.id}</Badge>
              {document.is_archived && <Badge variant="default" size="xs">Archived</Badge>}
              <Badge variant={document.status === 'completed' ? 'success' : 'warning'} size="xs" dot>
                {document.status}
              </Badge>
              <DocumentTypeBadge documentType={classification?.document_type || document.document_type} size="xs" />
              {classification?.needs_review && (
                <Badge variant="warning" size="xs" dot>
                  Classification Review
                </Badge>
              )}
              {workflow && (
                <>
                  <WorkflowStatusBadge status={workflow.workflow_status} size="xs" />
                  <WorkflowQueueBadge queue={workflow.assigned_queue} size="xs" />
                </>
              )}
            </div>
            <p className="text-[11px] text-slate-400 font-mono mt-0.5">
              Type: {document.document_type.toUpperCase()}
              {document.classification_confidence !== null && document.classification_confidence !== undefined
                ? ` (${Math.round(document.classification_confidence * 100)}%)`
                : ''}
              {' '}• Size: {(document.file_size / 1024).toFixed(1)} KB • Ingested: {new Date(document.created_at).toLocaleString()}
            </p>
          </div>
        </div>

        {/* Global Actions */}
        <div className="flex flex-wrap items-center gap-2">
          {isJobActive ? (
            <Button
              size="sm"
              variant="outline"
              isLoading={isJobActionLoading}
              onClick={() => handleCancelJob(latestJob.id)}
              leftIcon={<RefreshCw className="w-3.5 h-3.5 animate-spin text-brand-400" />}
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
                    leftIcon={<Cpu className="w-4 h-4 text-brand-400" />}
                  >
                    Run Unified Job
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    isLoading={isClassifying}
                    onClick={() => handleClassify(false)}
                    leftIcon={<Sparkles className="w-4 h-4 text-brand-400" />}
                  >
                    {classification ? 'Re-classify' : 'Classify Document'}
                  </Button>
                  <Button
                    size="sm"
                    variant="primary"
                    isLoading={isExtracting}
                    onClick={() => handleExtract()}
                    leftIcon={<Layers className="w-4 h-4" />}
                  >
                    Extract Fields
                  </Button>
                </>
              )}
            </>
          )}

          <Button
            size="sm"
            variant="outline"
            disabled={isJobActive}
            onClick={() => setExportModalOpen(true)}
            leftIcon={<Download className="w-3.5 h-3.5 text-brand-400" />}
            title={isJobActive ? 'Wait for background job to finish before exporting' : 'Export structured data (CSV, JSON, Excel)'}
          >
            Export
          </Button>

          <Button
            size="sm"
            variant="outline"
            disabled={isManaging}
            onClick={() => {
              setRenameInput(document.effective_name || document.display_name || document.filename || '');
              setRenameModalOpen(true);
            }}
            leftIcon={<Pencil className="w-3.5 h-3.5" />}
          >
            Rename
          </Button>

          <Button
            size="sm"
            variant="outline"
            disabled={isJobActive || isManaging}
            isLoading={isManaging}
            onClick={handleToggleArchive}
            leftIcon={
              document.is_archived ? (
                <ArchiveRestore className="w-3.5 h-3.5 text-emerald-400" />
              ) : (
                <Archive className="w-3.5 h-3.5" />
              )
            }
          >
            {document.is_archived ? 'Restore' : 'Archive'}
          </Button>

          <Button
            size="sm"
            variant="outline"
            disabled={isJobActive || isManaging}
            onClick={() => setDeleteModalOpen(true)}
            leftIcon={<Trash2 className="w-3.5 h-3.5 text-rose-400" />}
            title={isJobActive ? 'Cannot delete while background job active' : 'Delete document permanently'}
          >
            Delete
          </Button>

          <Button
            size="sm"
            variant="outline"
            onClick={loadDocumentData}
            title="Refresh state"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {/* Main Grid: Left metadata & Right Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column: Document Spec & Lifecycle */}
        <div className="space-y-6 lg:col-span-1">
          {/* Metadata Card */}
          <Card className="space-y-3 p-4">
            <CardHeader className="p-0 pb-2">
              <CardTitle className="text-xs uppercase tracking-wider text-slate-400">
                File Specifications
              </CardTitle>
            </CardHeader>
            <div className="space-y-2 text-xs divide-y divide-slate-800/60">
              <div className="flex justify-between py-1">
                <span className="text-slate-400">Stored Name:</span>
                <span className="font-mono text-slate-200 text-[11px] truncate max-w-[160px]" title={document.stored_filename}>
                  {document.stored_filename}
                </span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-slate-400">MIME Type:</span>
                <span className="font-mono text-slate-200 text-[11px]">{document.mime_type}</span>
              </div>
              <div className="flex justify-between py-1 items-center">
                <span className="text-slate-400">Classification:</span>
                <DocumentTypeBadge documentType={classification?.document_type || document.document_type} size="xs" />
              </div>
              <div className="flex justify-between py-1 items-center">
                <span className="text-slate-400">Class Confidence:</span>
                <ConfidenceIndicator score={classification?.confidence_score ?? document.classification_confidence} />
              </div>
              <div className="flex justify-between py-1">
                <span className="text-slate-400">Extraction Method:</span>
                <span className="font-mono text-brand-300 text-[11px]">
                  {extraction?.extraction_method || 'None'}
                </span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-slate-400">Processing Time:</span>
                <span className="font-mono text-slate-200 text-[11px]">
                  {extraction?.processing_time_ms ? `${extraction.processing_time_ms} ms` : 'N/A'}
                </span>
              </div>
            </div>
          </Card>

          {/* Pipeline Stepper */}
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
          />
        </div>

        {/* Right Column: Classification + Workflow + Tabbed Intelligence Workspace */}
        <div className="lg:col-span-2 space-y-4">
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

          <Tabs tabs={tabs} activeTab={activeTab} onChange={setActiveTab} />

          {activeTab === 'fields' && (
            <ExtractionPanel
              fields={fields}
              documentId={document.id}
              documentType={classification?.document_type || document.document_type}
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

          {activeTab === 'pipeline' && (
            <div className="space-y-4">
              <ProcessingPipeline
                document={document}
                extraction={extraction}
                classification={classification}
                workflow={workflow}
                fields={fields}
                isProcessing={isProcessing}
                isClassifying={isClassifying}
                isExtracting={isExtracting}
              />
            </div>
          )}
        </div>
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
        <div className="space-y-4 text-xs text-slate-300">
          <p>
            Confirm permanent deletion of{' '}
            <strong className="text-white">
              {document.effective_name || document.display_name || document.filename}
            </strong>{' '}
            (#{document.id})?
          </p>
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="ghost" onClick={() => setDeleteModalOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              variant="outline"
              isLoading={isManaging}
              onClick={handlePermanentDelete}
              className="border-rose-500/50 text-rose-300 hover:bg-rose-500/15"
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
        documentName={document.effective_name || document.display_name || document.filename}
        availableFields={fields.map((f) => f.field_name)}
        hasUnreviewedWarning={
          Boolean(classification?.needs_review) ||
          fields.some((f) => f.needs_review) ||
          workflow?.workflow_status !== 'approved'
        }
        reprocessReviewRequired={Boolean(workflow?.workflow_metadata?.review_required_after_reprocess)}
      />
    </div>
  );
}
