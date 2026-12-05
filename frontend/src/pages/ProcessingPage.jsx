import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  Cpu,
  RefreshCw,
  CheckCircle2,
  Clock,
  AlertCircle,
  FileText,
  GitBranch,
  Play,
  ShieldCheck,
  XCircle,
  RotateCcw,
} from 'lucide-react';
import { documentsApi, workflowsApi, jobsApi } from '../services/api';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { SkeletonCard } from '../components/ui/Skeleton';
import { DocumentTypeBadge } from '../components/classification/DocumentTypeBadge';
import { WorkflowStatusBadge, WorkflowQueueBadge } from '../components/workflows/WorkflowBadge';
import { useToast } from '../context/ToastContext';
import { extractApiErrorMessage } from '../utils/errorMessage';

const ACTIVE_JOB_STATES = new Set(['queued', 'running', 'retry_scheduled', 'cancelling']);

const JOB_BADGE_MAP = {
  queued: { label: 'Queued', variant: 'default' },
  running: { label: 'Running', variant: 'info' },
  retry_scheduled: { label: 'Retrying', variant: 'warning' },
  succeeded: { label: 'Succeeded', variant: 'success' },
  failed: { label: 'Failed', variant: 'danger' },
  cancelling: { label: 'Cancelling', variant: 'warning' },
  cancelled: { label: 'Cancelled', variant: 'default' },
};

export function ProcessingPage() {
  const [documents, setDocuments] = useState([]);
  const [workflows, setWorkflows] = useState([]);
  const [queueSummary, setQueueSummary] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [jobCounts, setJobCounts] = useState({});
  const [activeJobFilter, setActiveJobFilter] = useState('all');
  const [activeBucket, setActiveBucket] = useState('all');
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [processingId, setProcessingId] = useState(null);
  const [routingId, setRoutingId] = useState(null);
  const [jobActionId, setJobActionId] = useState(null);
  const [updatingWorkflowDocId, setUpdatingWorkflowDocId] = useState(null);

  const toast = useToast();

  const fetchQueueData = async ({ silent = false } = {}) => {
    try {
      if (!silent) setIsLoading(true);
      setLoadError(null);
      const [docData, wfData, summaryData, jobsData] = await Promise.all([
        documentsApi.list({ skip: 0, limit: 100 }),
        workflowsApi.list({ skip: 0, limit: 100 }),
        workflowsApi.getQueues(),
        jobsApi.list({ skip: 0, limit: 100 }).catch(() => ({ jobs: [], status_counts: {} })),
      ]);
      setDocuments(docData.documents || []);
      setWorkflows(wfData.workflows || []);
      setQueueSummary(summaryData);
      setJobs(jobsData.jobs || []);
      setJobCounts(jobsData.status_counts || {});
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Failed to load workflow and processing queues.');
      setLoadError(msg);
      if (!silent) toast.error(msg);
    } finally {
      if (!silent) setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchQueueData();
  }, []);

  const hasActiveJobs = jobs.some((j) => ACTIVE_JOB_STATES.has(j.status));

  useEffect(() => {
    if (!hasActiveJobs) return undefined;
    const timer = setInterval(() => {
      fetchQueueData({ silent: true });
    }, 2500);
    return () => clearInterval(timer);
  }, [hasActiveJobs]);

  const handleStartJob = async (docId) => {
    setProcessingId(docId);
    try {
      const job = await jobsApi.submitForDocument(docId, {});
      toast.success(`Queued background job #${job.id} (${job.requested_extraction_mode}).`);
      await fetchQueueData();
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Could not queue processing job.');
      toast.error(msg);
    } finally {
      setProcessingId(null);
    }
  };

  const handleRetryJob = async (jobId) => {
    setJobActionId(jobId);
    try {
      await jobsApi.retry(jobId);
      toast.success(`Job #${jobId} re-queued.`);
      await fetchQueueData();
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Retry failed.');
      toast.error(msg);
    } finally {
      setJobActionId(null);
    }
  };

  const handleCancelJob = async (jobId) => {
    setJobActionId(jobId);
    try {
      const res = await jobsApi.cancel(jobId);
      toast.info(`Job #${jobId}: ${res.status}.`);
      await fetchQueueData();
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Cancellation failed.');
      toast.error(msg);
    } finally {
      setJobActionId(null);
    }
  };

  const handleRouteDocument = async (docId) => {
    setRoutingId(docId);
    try {
      const wfRes = await workflowsApi.execute(docId, false);
      toast.success(`Routed to "${wfRes.assigned_queue}" (${wfRes.workflow_status}).`);
      await fetchQueueData();
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Workflow execution failed.');
      toast.error(msg);
    } finally {
      setRoutingId(null);
    }
  };

  const handleQuickApprove = async (docId) => {
    setUpdatingWorkflowDocId(docId);
    try {
      await workflowsApi.update(docId, {
        workflow_status: 'approved',
        reason: 'Approved from Workflow & Review Queue.',
      });
      toast.success('Document workflow approved.');
      await fetchQueueData();
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Approval failed.');
      toast.error(msg);
    } finally {
      setUpdatingWorkflowDocId(null);
    }
  };

  const activeJobDocIds = new Set(
    jobs.filter((j) => ACTIVE_JOB_STATES.has(j.status)).map((j) => j.document_id)
  );
  const pendingOcrDocs = documents.filter((d) => d.status === 'uploaded' && !activeJobDocIds.has(d.id));
  const unroutedCompletedDocs = documents.filter(
    (d) => d.status === 'completed' && !d.workflow_status
  );

  const pendingWorkflows = workflows.filter((w) => w.workflow_status === 'pending');
  const processingWorkflows = workflows.filter((w) => w.workflow_status === 'processing');
  const reviewWorkflows = workflows.filter((w) => w.workflow_status === 'awaiting_review');
  const completedWorkflows = workflows.filter(
    (w) => w.workflow_status === 'completed' || w.workflow_status === 'approved'
  );
  const failedWorkflows = workflows.filter(
    (w) => w.workflow_status === 'failed' || w.workflow_status === 'rejected'
  );

  const filteredWorkflows = workflows.filter((w) => {
    if (activeBucket === 'pending') return w.workflow_status === 'pending';
    if (activeBucket === 'processing') return w.workflow_status === 'processing';
    if (activeBucket === 'awaiting_review') return w.workflow_status === 'awaiting_review';
    if (activeBucket === 'completed')
      return w.workflow_status === 'completed' || w.workflow_status === 'approved';
    if (activeBucket === 'failed')
      return w.workflow_status === 'failed' || w.workflow_status === 'rejected';
    return true;
  });

  const filteredJobs = jobs.filter((j) => {
    if (activeJobFilter === 'all') return true;
    return j.status === activeJobFilter;
  });

  const bucketTabs = [
    { id: 'all', label: `All (${workflows.length})` },
    { id: 'pending', label: `Pending (${pendingWorkflows.length})` },
    { id: 'processing', label: `Processing (${processingWorkflows.length})` },
    { id: 'awaiting_review', label: `Human Review (${reviewWorkflows.length})` },
    { id: 'completed', label: `Approved / Completed (${completedWorkflows.length})` },
    { id: 'failed', label: `Failed / Rejected (${failedWorkflows.length})` },
  ];

  const jobFilterTabs = [
    { id: 'all', label: `All (${jobs.length})` },
    { id: 'queued', label: `Queued (${jobCounts.queued ?? 0})` },
    { id: 'running', label: `Running (${jobCounts.running ?? 0})` },
    { id: 'retry_scheduled', label: `Retrying (${jobCounts.retry_scheduled ?? 0})` },
    { id: 'succeeded', label: `Succeeded (${jobCounts.succeeded ?? 0})` },
    { id: 'failed', label: `Failed (${jobCounts.failed ?? 0})` },
    { id: 'cancelled', label: `Cancelled (${jobCounts.cancelled ?? 0})` },
  ];

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3 pb-4 border-b border-edge">
        <div>
          <h1 className="font-serif text-2xl sm:text-3xl font-bold text-ink tracking-tight">
            Processing &amp; Workflow Queues
          </h1>
          <p className="text-xs text-ink-muted mt-1">
            Monitor background pipeline jobs, retries, and active review queue assignments
          </p>
        </div>
        <Button
          size="sm"
          variant="outline"
          onClick={() => fetchQueueData()}
          isLoading={isLoading}
          leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
        >
          Refresh Queues
        </Button>
      </div>

      {/* Error State */}
      {loadError && (
        <div
          role="alert"
          className="p-3.5 rounded-md bg-status-danger-bg border border-status-danger/30 flex items-center gap-2.5 text-xs text-status-danger"
        >
          <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{loadError}</span>
        </div>
      )}

      {/* Joined 5-Cell Queue KPI Ledger */}
      <section
        aria-label="Queue summary metrics"
        className="bg-panel border border-edge rounded-lg overflow-hidden grid grid-cols-2 lg:grid-cols-5 [&>*]:border-edge [&>*:nth-child(odd)]:border-r lg:[&>*]:border-r lg:[&>*:last-child]:border-r-0 [&>*:nth-child(-n+4)]:border-b lg:[&>*]:border-b-0"
      >
        <div className="p-3.5 sm:p-4">
          <span className="text-xs font-medium text-ink-muted block">Pending Workflows</span>
          <span className="font-serif text-xl sm:text-2xl font-bold text-ink tabular-nums mt-1 block">
            {pendingWorkflows.length}
          </span>
        </div>
        <div className="p-3.5 sm:p-4">
          <span className="text-xs font-medium text-status-info block">Active Jobs</span>
          <span className="font-serif text-xl sm:text-2xl font-bold text-status-info tabular-nums mt-1 block">
            {(jobCounts.queued ?? 0) + (jobCounts.running ?? 0) + (jobCounts.retry_scheduled ?? 0)}
          </span>
        </div>
        <div className="p-3.5 sm:p-4">
          <span className="text-xs font-medium text-status-warning block">Human Review</span>
          <span className="font-serif text-xl sm:text-2xl font-bold text-status-warning tabular-nums mt-1 block">
            {reviewWorkflows.length}
          </span>
        </div>
        <div className="p-3.5 sm:p-4">
          <span className="text-xs font-medium text-status-success block">Completed</span>
          <span className="font-serif text-xl sm:text-2xl font-bold text-status-success tabular-nums mt-1 block">
            {queueSummary?.status_counts?.completed ?? completedWorkflows.length}
          </span>
        </div>
        <div className="p-3.5 sm:p-4 col-span-2 lg:col-span-1">
          <span className="text-xs font-medium text-status-danger block">Failed / Rejected</span>
          <span className="font-serif text-xl sm:text-2xl font-bold text-status-danger tabular-nums mt-1 block">
            {failedWorkflows.length}
          </span>
        </div>
      </section>

      {/* Background Pipeline Jobs Panel */}
      <section className="bg-panel border border-edge rounded-lg overflow-hidden">
        <div className="px-4 py-3 border-b border-edge bg-subtle flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-ink">Background Processing Jobs</h2>
            {hasActiveJobs && (
              <Badge variant="info" size="xs" dot>Live Polling</Badge>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter processing jobs">
            {jobFilterTabs.map((tab) => (
              <button
                key={tab.id}
                type="button"
                aria-pressed={activeJobFilter === tab.id}
                onClick={() => setActiveJobFilter(tab.id)}
                className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary ${
                  activeJobFilter === tab.id
                    ? 'bg-accent text-on-accent'
                    : 'text-ink-secondary hover:text-ink hover:bg-hover'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        <div className="divide-y divide-edge">
          {isLoading && jobs.length === 0 ? (
            <div className="p-4 grid grid-cols-1 md:grid-cols-2 gap-3">
              <SkeletonCard />
              <SkeletonCard />
            </div>
          ) : filteredJobs.length === 0 ? (
            <div className="p-8 text-center text-xs text-ink-muted space-y-1">
              <Clock className="w-6 h-6 text-ink-muted mx-auto" aria-hidden="true" />
              <p className="font-semibold text-ink">No background processing jobs in this filter</p>
              <p>Submit a document for automated processing from Upload or Document Details.</p>
            </div>
          ) : (
            filteredJobs.map((job) => {
              const badge = JOB_BADGE_MAP[job.status] || { label: job.status, variant: 'default' };
              const canCancel = ['queued', 'running', 'retry_scheduled'].includes(job.status);
              const canRetry = ['failed', 'cancelled'].includes(job.status);

              return (
                <div
                  key={job.id}
                  className="px-4 py-3.5 flex flex-col lg:flex-row lg:items-center justify-between gap-3 hover:bg-subtle transition-colors"
                >
                  <div className="space-y-1.5 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={badge.variant} size="xs" dot>
                        {badge.label}
                      </Badge>
                      <span className="text-xs font-mono tabular-nums text-ink-muted">Job #{job.id}</span>
                      <Link
                        to={`/documents/${job.document_id}`}
                        className="text-xs font-semibold text-ink hover:text-accent hover:underline truncate max-w-xs"
                      >
                        {job.filename || `Document #${job.document_id}`}
                      </Link>
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-subtle border border-edge text-ink-secondary">
                        Mode: {(job.executed_extraction_mode || job.requested_extraction_mode).replace(/_/g, ' ')}
                      </span>
                      <span className="text-xs font-mono tabular-nums text-ink-muted">
                        Attempt {job.attempt_count}/{job.max_attempts}
                      </span>
                      {job.duration_ms !== null && job.duration_ms !== undefined && (
                        <span className="text-xs font-mono tabular-nums text-ink-muted">
                          {job.duration_ms} ms
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-3 max-w-md">
                      <div className="flex-1 bg-hover rounded-full h-1.5 overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-all ${
                            job.status === 'failed'
                              ? 'bg-status-danger'
                              : job.status === 'succeeded'
                                ? 'bg-status-success'
                                : 'bg-accent'
                          }`}
                          style={{ width: `${job.progress_percentage}%` }}
                        />
                      </div>
                      <span className="text-xs font-mono tabular-nums text-ink-secondary">
                        {job.progress_percentage}% · {job.current_stage}
                      </span>
                    </div>

                    {job.error_message && (
                      <p className="text-xs text-status-danger line-clamp-2">
                        {job.error_code ? `[${job.error_code}] ` : ''}
                        {job.error_message}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    {canCancel && (
                      <Button
                        size="xs"
                        variant="outline"
                        isLoading={jobActionId === job.id}
                        onClick={() => handleCancelJob(job.id)}
                        leftIcon={<XCircle className="w-3.5 h-3.5 text-status-danger" />}
                      >
                        Cancel
                      </Button>
                    )}
                    {canRetry && (
                      <Button
                        size="xs"
                        variant="primary"
                        isLoading={jobActionId === job.id}
                        onClick={() => handleRetryJob(job.id)}
                        leftIcon={<RotateCcw className="w-3.5 h-3.5" />}
                      >
                        Retry
                      </Button>
                    )}
                    <Link to={`/documents/${job.document_id}`}>
                      <Button size="xs" variant="outline">
                        Workspace
                      </Button>
                    </Link>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </section>

      {/* Queue Distribution Strip */}
      {queueSummary && queueSummary.queues.length > 0 && (
        <section className="bg-panel border border-edge rounded-lg p-3.5 flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted mr-1 inline-flex items-center gap-1.5">
            <GitBranch className="w-3.5 h-3.5 text-accent" aria-hidden="true" />
            Queue Distribution:
          </span>
          {queueSummary.queues.map((q) => (
            <div
              key={q.queue_name}
              className="flex items-center gap-1.5 bg-subtle border border-edge rounded-md px-2 py-1"
            >
              <WorkflowQueueBadge queue={q.queue_name} size="xs" />
              <span className="text-xs font-mono tabular-nums font-semibold text-ink">{q.count}</span>
            </div>
          ))}
        </section>
      )}

      {/* Active Workflow Queues Table */}
      <section className="bg-panel border border-edge rounded-lg overflow-hidden">
        <div className="px-4 py-3 border-b border-edge bg-subtle flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <GitBranch className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-ink">Document Workflow Queues</h2>
          </div>

          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter workflow queues">
            {bucketTabs.map((tab) => (
              <button
                key={tab.id}
                type="button"
                aria-pressed={activeBucket === tab.id}
                onClick={() => setActiveBucket(tab.id)}
                className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary ${
                  activeBucket === tab.id
                    ? 'bg-accent text-on-accent'
                    : 'text-ink-secondary hover:text-ink hover:bg-hover'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        <div className="divide-y divide-edge">
          {isLoading ? (
            <div className="p-4 grid grid-cols-1 md:grid-cols-2 gap-3">
              <SkeletonCard />
              <SkeletonCard />
            </div>
          ) : filteredWorkflows.length === 0 ? (
            <div className="p-8 text-center text-xs text-ink-muted space-y-1">
              <CheckCircle2 className="w-6 h-6 text-ink-muted mx-auto" aria-hidden="true" />
              <p className="font-semibold text-ink">No documents in this workflow view</p>
              <p>Process and route documents to populate this queue.</p>
            </div>
          ) : (
            filteredWorkflows.map((wf) => (
              <div
                key={wf.id}
                className="px-4 py-3.5 flex flex-col md:flex-row md:items-center justify-between gap-3 hover:bg-subtle transition-colors"
              >
                <div className="flex items-start gap-2.5 min-w-0">
                  <FileText className="w-4 h-4 text-accent shrink-0 mt-0.5" aria-hidden="true" />
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={`/documents/${wf.document_id}`}
                        className="text-xs font-semibold text-ink hover:text-accent hover:underline truncate max-w-xs"
                      >
                        {wf.filename}
                      </Link>
                      <DocumentTypeBadge documentType={wf.document_type} size="xs" />
                      <WorkflowStatusBadge status={wf.workflow_status} size="xs" />
                      <WorkflowQueueBadge queue={wf.assigned_queue} size="xs" />
                    </div>
                    {wf.routing_reason && (
                      <p className="text-xs text-ink-muted line-clamp-2">{wf.routing_reason}</p>
                    )}
                    {wf.workflow_status === 'rejected' && wf.rejection_reason && (
                      <p className="text-xs text-status-danger">
                        Rejection reason: {wf.rejection_reason}
                      </p>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {wf.workflow_status === 'awaiting_review' && (
                    <Button
                      size="xs"
                      variant="success"
                      isLoading={updatingWorkflowDocId === wf.document_id}
                      onClick={() => handleQuickApprove(wf.document_id)}
                      leftIcon={<ShieldCheck className="w-3.5 h-3.5" />}
                    >
                      Approve
                    </Button>
                  )}
                  <Link to={`/documents/${wf.document_id}`}>
                    <Button size="xs" variant="outline">
                      Inspect Workspace
                    </Button>
                  </Link>
                </div>
              </div>
            ))
          )}
        </div>
      </section>

      {/* Pending OCR Ingestion Queue */}
      <section className="bg-panel border border-edge rounded-lg overflow-hidden">
        <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-ink">Pending Automated Pipeline Queue</h2>
            <Badge variant="warning" size="xs" className="font-mono tabular-nums">
              {pendingOcrDocs.length} Pending
            </Badge>
          </div>
        </div>

        <div className="divide-y divide-edge">
          {pendingOcrDocs.length === 0 ? (
            <div className="p-8 text-center text-xs text-ink-muted space-y-1">
              <CheckCircle2 className="w-6 h-6 text-status-success mx-auto" aria-hidden="true" />
              <p className="font-semibold text-ink">All uploaded documents have jobs or are completed</p>
              <p>No documents currently waiting for initial pipeline submission.</p>
            </div>
          ) : (
            pendingOcrDocs.map((doc) => (
              <div
                key={doc.id}
                className="px-4 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-subtle transition-colors"
              >
                <div className="flex items-start gap-2.5 min-w-0">
                  <FileText className="w-4 h-4 text-accent shrink-0 mt-0.5" aria-hidden="true" />
                  <div className="min-w-0">
                    <h3 className="text-xs font-semibold text-ink truncate">{doc.filename}</h3>
                    <p className="text-[11px] text-ink-muted font-mono tabular-nums">
                      #{doc.id} · {doc.mime_type} · Uploaded {new Date(doc.created_at).toLocaleDateString()}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <Button
                    size="xs"
                    variant="primary"
                    isLoading={processingId === doc.id}
                    onClick={() => handleStartJob(doc.id)}
                    leftIcon={<Cpu className="w-3.5 h-3.5" />}
                  >
                    Queue Pipeline Job
                  </Button>
                  <Link to={`/documents/${doc.id}`}>
                    <Button size="xs" variant="outline">
                      Details
                    </Button>
                  </Link>
                </div>
              </div>
            ))
          )}
        </div>
      </section>

      {/* Unrouted Completed Documents */}
      {unroutedCompletedDocs.length > 0 && (
        <section className="bg-panel border border-edge rounded-lg overflow-hidden">
          <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Play className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-ink">Processed Documents Awaiting Workflow Routing</h2>
              <Badge variant="info" size="xs" className="font-mono tabular-nums">
                {unroutedCompletedDocs.length} Ready
              </Badge>
            </div>
          </div>

          <div className="divide-y divide-edge">
            {unroutedCompletedDocs.map((doc) => (
              <div
                key={doc.id}
                className="px-4 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-subtle transition-colors"
              >
                <div className="flex items-start gap-2.5 min-w-0">
                  <FileText className="w-4 h-4 text-accent shrink-0 mt-0.5" aria-hidden="true" />
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-xs font-semibold text-ink truncate">{doc.filename}</h3>
                      <DocumentTypeBadge documentType={doc.document_type} size="xs" />
                    </div>
                    <p className="text-[11px] text-ink-muted font-mono tabular-nums">
                      #{doc.id} · Processing completed · Ready for workflow routing
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <Button
                    size="xs"
                    variant="primary"
                    isLoading={routingId === doc.id}
                    onClick={() => handleRouteDocument(doc.id)}
                    leftIcon={<Play className="w-3.5 h-3.5" />}
                  >
                    Execute Workflow
                  </Button>
                  <Link to={`/documents/${doc.id}`}>
                    <Button size="xs" variant="outline">
                      Details
                    </Button>
                  </Link>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
