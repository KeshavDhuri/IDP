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
} from 'lucide-react';
import { documentsApi, workflowsApi } from '../services/api';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { DocumentTypeBadge } from '../components/classification/DocumentTypeBadge';
import { WorkflowStatusBadge, WorkflowQueueBadge } from '../components/workflows/WorkflowBadge';
import { useToast } from '../context/ToastContext';

export function ProcessingPage() {
  const [documents, setDocuments] = useState([]);
  const [workflows, setWorkflows] = useState([]);
  const [queueSummary, setQueueSummary] = useState(null);
  const [activeBucket, setActiveBucket] = useState('all'); // 'all' | 'pending' | 'processing' | 'awaiting_review' | 'completed' | 'failed'
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [processingId, setProcessingId] = useState(null);
  const [routingId, setRoutingId] = useState(null);
  const [updatingWorkflowDocId, setUpdatingWorkflowDocId] = useState(null);

  const toast = useToast();

  const fetchQueueData = async () => {
    try {
      setIsLoading(true);
      setLoadError(null);
      const [docData, wfData, summaryData] = await Promise.all([
        documentsApi.list({ skip: 0, limit: 100 }),
        workflowsApi.list({ skip: 0, limit: 100 }),
        workflowsApi.getQueues(),
      ]);
      setDocuments(docData.documents || []);
      setWorkflows(wfData.workflows || []);
      setQueueSummary(summaryData);
    } catch (err) {
      const msg = err.response?.data?.message || 'Failed to load workflow and processing queues.';
      setLoadError(msg);
      toast.error(msg);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchQueueData();
  }, []);

  const handleProcess = async (docId) => {
    setProcessingId(docId);
    try {
      const res = await documentsApi.process(docId);
      toast.success(`Processed "${res.extraction_method}" in ${res.processing_time_ms}ms.`);
      try {
        await documentsApi.classify(docId, false);
      } catch (clsErr) {
        console.log('Post-OCR auto-classification skipped:', clsErr);
      }
      try {
        const wfRes = await workflowsApi.execute(docId, false);
        toast.info(`Routed to "${wfRes.assigned_queue}" (${wfRes.workflow_status}).`);
      } catch (wfErr) {
        console.log('Post-OCR workflow execution skipped:', wfErr);
      }
      await fetchQueueData();
    } catch (err) {
      const msg = err.response?.data?.message || err.message || 'Processing failed.';
      toast.error(msg);
    } finally {
      setProcessingId(null);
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

  const pendingOcrDocs = documents.filter((d) => d.status === 'uploaded');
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

  const bucketTabs = [
    { id: 'all', label: `All (${workflows.length})` },
    { id: 'pending', label: `Pending (${pendingWorkflows.length})` },
    { id: 'processing', label: `Processing (${processingWorkflows.length})` },
    { id: 'awaiting_review', label: `Human Review (${reviewWorkflows.length})` },
    { id: 'completed', label: `Approved / Completed (${completedWorkflows.length})` },
    { id: 'failed', label: `Failed / Rejected (${failedWorkflows.length})` },
  ];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-white tracking-tight">Workflow & Processing Queues</h2>
          <p className="text-xs text-slate-400">
            Monitor OCR execution, automated queue routing, human review queues, and workflow completions.
          </p>
        </div>
        <Button
          size="sm"
          variant="outline"
          onClick={fetchQueueData}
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
              <p className="text-xs font-medium text-slate-400">Pending</p>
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
              <p className="text-xs font-medium text-sky-300">Processing</p>
              <p className="text-2xl font-bold font-mono text-white mt-1">
                {processingWorkflows.length}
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
            <h3 className="text-sm font-semibold text-white">Pending OCR & Auto-Routing Queue</h3>
            <Badge variant="warning" size="xs">{pendingOcrDocs.length} Pending</Badge>
          </div>
        </div>

        <div className="divide-y divide-slate-800/60">
          {pendingOcrDocs.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-400 space-y-1">
              <CheckCircle2 className="w-6 h-6 text-emerald-400 mx-auto" />
              <p className="font-semibold text-slate-300">All uploaded documents are processed</p>
              <p>No documents currently awaiting OCR or text extraction.</p>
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
                    onClick={() => handleProcess(doc.id)}
                    leftIcon={<Cpu className="w-3 h-3" />}
                  >
                    Run OCR & Route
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
