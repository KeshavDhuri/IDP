import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  Cpu,
  RefreshCw,
  CheckCircle2,
  Clock,
  AlertCircle,
  FileText,
  Sparkles,
  AlertTriangle,
  GitBranch,
  Play,
  ShieldCheck,
  XCircle,
  RotateCcw,
} from 'lucide-react';
import { documentsApi, workflowsApi, jobsApi } from '../services/api';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { DocumentTypeBadge } from '../components/classification/DocumentTypeBadge';
import { WorkflowStatusBadge, WorkflowQueueBadge } from '../components/workflows/WorkflowBadge';
import { useToast } from '../context/ToastContext';

const ACTIVE_JOB_STATES = new Set(['queued', 'running', 'retry_scheduled', 'cancelling']);

const JOB_BADGE_MAP = {
  queued: { label: 'Queued', variant: 'default' },
  running: { label: 'Running', variant: 'brand' },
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
      const msg = err.response?.data?.message || 'Failed to load workflow and processing queues.';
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
      const msg =
        err.response?.data?.error?.message ||
        err.response?.data?.message ||
        err.message ||
        'Could not queue processing job.';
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
      const msg = err.response?.data?.error?.message || err.message || 'Retry failed.';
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
      const msg = err.response?.data?.error?.message || err.message || 'Cancellation failed.';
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
      const msg = err.response?.data?.error?.message || err.message || 'Workflow execution failed.';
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
      const msg = err.response?.data?.error?.message || err.message || 'Approval failed.';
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
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-white tracking-tight">Workflow & Processing Queues</h2>
          <p className="text-xs text-slate-400">
            Monitor background pipeline jobs, OCR & hybrid extraction progress, retries, and workflow queues.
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
        <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 flex items-center gap-3 text-xs text-rose-300">
          <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>{loadError}</span>
        </div>
      )}

      {/* Workflow KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <Card className="p-4 border-slate-700/80 bg-surface-900">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-slate-400">Pending Workflows</p>
              <p className="text-2xl font-bold font-mono text-white mt-1">
                {pendingWorkflows.length}
              </p>
            </div>
            <Clock className="w-5 h-5 text-slate-400 opacity-80" />
          </div>
        </Card>

        <Card className="p-4 border-sky-500/30 bg-sky-500/5">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-sky-300">Active Jobs</p>
              <p className="text-2xl font-bold font-mono text-white mt-1">
                {(jobCounts.queued ?? 0) + (jobCounts.running ?? 0) + (jobCounts.retry_scheduled ?? 0)}
              </p>
            </div>
            <Cpu className="w-5 h-5 text-sky-400 opacity-80" />
          </div>
        </Card>

        <Card className="p-4 border-amber-500/30 bg-amber-500/5">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-amber-300">Human Review</p>
              <p className="text-2xl font-bold font-mono text-white mt-1">
                {reviewWorkflows.length}
              </p>
            </div>
            <AlertTriangle className="w-5 h-5 text-amber-400 opacity-80" />
          </div>
        </Card>

        <Card className="p-4 border-emerald-500/30 bg-emerald-500/5">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-emerald-300">Completed</p>
              <p className="text-2xl font-bold font-mono text-white mt-1">
                {queueSummary?.status_counts?.completed ?? completedWorkflows.length}
              </p>
            </div>
            <CheckCircle2 className="w-5 h-5 text-emerald-400 opacity-80" />
          </div>
        </Card>

        <Card className="p-4 border-rose-500/30 bg-rose-500/5">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-rose-300">Failed / Rejected</p>
              <p className="text-2xl font-bold font-mono text-white mt-1">
                {failedWorkflows.length}
              </p>
            </div>
            <XCircle className="w-5 h-5 text-rose-400 opacity-80" />
          </div>
        </Card>
      </div>

      {/* Background Pipeline Jobs Panel */}
      <Card className="p-0 overflow-hidden">
        <div className="p-4 border-b border-slate-800 bg-surface-900 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-brand-400" />
            <h3 className="text-sm font-semibold text-white">Background Processing Jobs</h3>
            {hasActiveJobs && (
              <Badge variant="brand" size="xs" dot>Live Polling</Badge>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {jobFilterTabs.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setActiveJobFilter(tab.id)}
                className={`px-2 py-1 rounded-md text-[11px] font-medium transition-all ${
                  activeJobFilter === tab.id
                    ? 'bg-brand-600 text-white'
                    : 'text-slate-400 hover:text-white hover:bg-surface-800'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        <div className="divide-y divide-slate-800/60">
          {filteredJobs.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-400 space-y-1">
              <Clock className="w-6 h-6 text-slate-500 mx-auto" />
              <p className="font-semibold text-slate-300">No background processing jobs in this filter</p>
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
                  className="p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-3 hover:bg-surface-850/50 transition-colors"
                >
                  <div className="space-y-1.5 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={badge.variant} size="xs" dot>
                        {badge.label}
                      </Badge>
                      <span className="text-[11px] font-mono text-slate-400">Job #{job.id}</span>
                      <Link
                        to={`/documents/${job.document_id}`}
                        className="text-xs font-semibold text-white hover:text-brand-300 truncate max-w-xs"
                      >
                        {job.filename || `Document #${job.document_id}`}
                      </Link>
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-surface-900 border border-slate-700 text-slate-300">
                        Mode: {(job.executed_extraction_mode || job.requested_extraction_mode).replace(/_/g, ' ')}
                      </span>
                      <span className="text-[10px] font-mono text-slate-400">
                        Attempt {job.attempt_count}/{job.max_attempts}
                      </span>
                      {job.duration_ms !== null && job.duration_ms !== undefined && (
                        <span className="text-[10px] font-mono text-slate-400">
                          {job.duration_ms}ms
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-3 max-w-md">
                      <div className="flex-1 bg-slate-800 rounded-full h-1.5 overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-all ${
                            job.status === 'failed'
                              ? 'bg-rose-500'
                              : job.status === 'succeeded'
                              ? 'bg-emerald-500'
                              : 'bg-brand-500'
                          }`}
                          style={{ width: `${job.progress_percentage}%` }}
                        />
                      </div>
                      <span className="text-[11px] font-mono text-slate-300">
                        {job.progress_percentage}% • {job.current_stage}
                      </span>
                    </div>

                    {job.error_message && (
                      <p className="text-[11px] text-rose-300 line-clamp-2">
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
                        leftIcon={<XCircle className="w-3 h-3 text-rose-400" />}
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
                        leftIcon={<RotateCcw className="w-3 h-3" />}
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
      </Card>

      {/* Queue Distribution Strip */}
      {queueSummary && queueSummary.queues.length > 0 && (
        <Card className="p-4 flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mr-2 flex items-center gap-1.5">
            <GitBranch className="w-3.5 h-3.5 text-brand-400" />
            Queue Distribution:
          </span>
          {queueSummary.queues.map((q) => (
            <div
              key={q.queue_name}
              className="flex items-center gap-1.5 bg-surface-950/70 border border-slate-800 rounded-lg px-2 py-1"
            >
              <WorkflowQueueBadge queue={q.queue_name} size="xs" />
              <span className="text-xs font-mono font-semibold text-white">{q.count}</span>
            </div>
          ))}
        </Card>
      )}

      {/* Active Workflow Queues Table */}
      <Card className="p-0 overflow-hidden">
        <div className="p-4 border-b border-slate-800 bg-surface-900 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <GitBranch className="w-4 h-4 text-brand-400" />
            <h3 className="text-sm font-semibold text-white">Document Workflow Queues</h3>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {bucketTabs.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setActiveBucket(tab.id)}
                className={`px-2.5 py-1 rounded-md text-xs font-medium transition-all ${
                  activeBucket === tab.id
                    ? 'bg-brand-600 text-white'
                    : 'text-slate-400 hover:text-white hover:bg-surface-800'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        <div className="divide-y divide-slate-800/60">
          {isLoading ? (
            <div className="p-8 text-center text-xs text-slate-400 space-y-2">
              <RefreshCw className="w-6 h-6 animate-spin mx-auto text-brand-400" />
              <p>Loading workflow queues...</p>
            </div>
          ) : filteredWorkflows.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-400 space-y-1">
              <CheckCircle2 className="w-6 h-6 text-slate-500 mx-auto" />
              <p className="font-semibold text-slate-300">No documents in this workflow view</p>
              <p>Process and route documents to populate this queue.</p>
            </div>
          ) : (
            filteredWorkflows.map((wf) => (
              <div
                key={wf.id}
                className="p-4 flex flex-col md:flex-row md:items-center justify-between gap-3 hover:bg-surface-850/50 transition-colors"
              >
                <div className="flex items-start gap-3 min-w-0">
                  <div className="p-2 rounded-lg bg-surface-800 border border-slate-700 text-brand-400 shrink-0">
                    <FileText className="w-4 h-4" />
                  </div>
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={`/documents/${wf.document_id}`}
                        className="text-xs font-semibold text-white hover:text-brand-300 truncate max-w-xs"
                      >
                        {wf.filename}
                      </Link>
                      <DocumentTypeBadge documentType={wf.document_type} size="xs" />
                      <WorkflowStatusBadge status={wf.workflow_status} size="xs" />
                      <WorkflowQueueBadge queue={wf.assigned_queue} size="xs" />
                    </div>
                    {wf.routing_reason && (
                      <p className="text-[11px] text-slate-400 line-clamp-2">{wf.routing_reason}</p>
                    )}
                    {wf.workflow_status === 'rejected' && wf.rejection_reason && (
                      <p className="text-[11px] text-rose-300">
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
                      leftIcon={<ShieldCheck className="w-3 h-3" />}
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
      </Card>

      {/* Pending OCR Ingestion Queue */}
      <Card className="p-0 overflow-hidden">
        <div className="p-4 border-b border-slate-800 bg-surface-900 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-amber-400" />
            <h3 className="text-sm font-semibold text-white">Pending Automated Pipeline Queue</h3>
            <Badge variant="warning" size="xs">{pendingOcrDocs.length} Pending</Badge>
          </div>
        </div>

        <div className="divide-y divide-slate-800/60">
          {pendingOcrDocs.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-400 space-y-1">
              <CheckCircle2 className="w-6 h-6 text-emerald-400 mx-auto" />
              <p className="font-semibold text-slate-300">All uploaded documents have jobs or are completed</p>
              <p>No documents currently waiting for initial pipeline submission.</p>
            </div>
          ) : (
            pendingOcrDocs.map((doc) => (
              <div
                key={doc.id}
                className="p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 hover:bg-surface-850/50 transition-colors"
              >
                <div className="flex items-center gap-3">
                  <div className="p-2 rounded-lg bg-surface-800 border border-slate-700 text-brand-400">
                    <FileText className="w-4 h-4" />
                  </div>
                  <div>
                    <h4 className="text-xs font-semibold text-white">{doc.filename}</h4>
                    <p className="text-[11px] text-slate-400 font-mono">
                      #{doc.id} • {doc.mime_type} • Uploaded {new Date(doc.created_at).toLocaleDateString()}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <Button
                    size="xs"
                    variant="primary"
                    isLoading={processingId === doc.id}
                    onClick={() => handleStartJob(doc.id)}
                    leftIcon={<Cpu className="w-3 h-3" />}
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
      </Card>

      {/* Unrouted Completed Documents */}
      {unroutedCompletedDocs.length > 0 && (
        <Card className="p-0 overflow-hidden">
          <div className="p-4 border-b border-slate-800 bg-surface-900 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-brand-400" />
              <h3 className="text-sm font-semibold text-white">Processed Documents Awaiting Workflow Routing</h3>
              <Badge variant="brand" size="xs">{unroutedCompletedDocs.length} Ready</Badge>
            </div>
          </div>

          <div className="divide-y divide-slate-800/60">
            {unroutedCompletedDocs.map((doc) => (
              <div
                key={doc.id}
                className="p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 hover:bg-surface-850/50 transition-colors"
              >
                <div className="flex items-center gap-3">
                  <div className="p-2 rounded-lg bg-surface-800 border border-slate-700 text-brand-400">
                    <FileText className="w-4 h-4" />
                  </div>
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <h4 className="text-xs font-semibold text-white">{doc.filename}</h4>
                      <DocumentTypeBadge documentType={doc.document_type} size="xs" />
                    </div>
                    <p className="text-[11px] text-slate-400 font-mono">
                      #{doc.id} • OCR completed • Ready for workflow routing
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <Button
                    size="xs"
                    variant="primary"
                    isLoading={routingId === doc.id}
                    onClick={() => handleRouteDocument(doc.id)}
                    leftIcon={<Play className="w-3 h-3" />}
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
        </Card>
      )}
    </div>
  );
}
