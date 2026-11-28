import React, { useState } from 'react';
import {
  GitBranch,
  Play,
  ShieldCheck,
  XCircle,
  CheckCircle2,
  History,
  RefreshCw,
  AlertTriangle,
  Info,
  RotateCcw,
} from 'lucide-react';
import { Card } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { WorkflowStatusBadge, WorkflowQueueBadge, WORKFLOW_QUEUES } from './WorkflowBadge';
import { workflowsApi } from '../../services/api';
import { useToast } from '../../context/ToastContext';

export function WorkflowPanel({
  document,
  workflow,
  history = [],
  onExecuteWorkflow,
  onWorkflowUpdated,
  isExecuting = false,
}) {
  const [isUpdating, setIsUpdating] = useState(false);
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [rejectionReason, setRejectionReason] = useState('');
  const [selectedQueue, setSelectedQueue] = useState(workflow?.assigned_queue || 'Manual Review');
  const toast = useToast();

  const status = workflow?.workflow_status;
  const canApprove = status === 'awaiting_review' || status === 'processing';
  const canReject = status === 'awaiting_review' || status === 'processing' || status === 'approved';
  const canComplete = status === 'approved' || status === 'processing';
  const canReopen = status === 'rejected' || status === 'failed';

  const handleTransition = async (payload, successMsg) => {
    setIsUpdating(true);
    try {
      const updated = await workflowsApi.update(document.id, payload);
      toast.success(successMsg);
      setShowRejectBox(false);
      setRejectionReason('');
      if (onWorkflowUpdated) onWorkflowUpdated(updated);
    } catch (err) {
      const msg =
        err.response?.data?.error?.message ||
        err.response?.data?.message ||
        err.message ||
        'Workflow update failed.';
      toast.error(msg);
    } finally {
      setIsUpdating(false);
    }
  };

  return (
    <Card className="p-0 overflow-hidden space-y-0">
      {/* Header */}
      <div className="p-4 border-b border-slate-800 bg-surface-900 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <GitBranch className="w-4 h-4 text-brand-400" />
          <h3 className="text-sm font-semibold text-white">Workflow Automation & Routing</h3>
          {workflow ? (
            <>
              <WorkflowStatusBadge status={workflow.workflow_status} size="xs" />
              {workflow.is_manually_reviewed && (
                <Badge variant="success" size="xs">
                  Human Decision Recorded
                </Badge>
              )}
            </>
          ) : (
            <Badge variant="default" size="xs">Not Routed</Badge>
          )}
        </div>

        <Button
          size="xs"
          variant={workflow ? 'outline' : 'primary'}
          isLoading={isExecuting}
          onClick={() => onExecuteWorkflow && onExecuteWorkflow(false)}
          leftIcon={workflow ? <RefreshCw className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
          title={
            workflow?.is_manually_reviewed
              ? 'Manual decisions are preserved during automatic re-evaluation'
              : 'Evaluate workflow routing rules'
          }
        >
          {workflow ? 'Re-evaluate Workflow' : 'Execute Workflow'}
        </Button>
      </div>

      {/* Body */}
      <div className="p-4 space-y-4">
        {!workflow ? (
          <div className="p-4 rounded-xl bg-surface-950/60 border border-slate-800 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
            <div className="flex items-start gap-2.5">
              <Info className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" />
              <div className="space-y-0.5">
                <p className="text-xs font-semibold text-white">No workflow initialized yet</p>
                <p className="text-[11px] text-slate-400">
                  Execute the workflow engine to evaluate extraction, classification, and review rules and assign a queue.
                </p>
              </div>
            </div>
            <Button
              size="xs"
              variant="primary"
              isLoading={isExecuting}
              onClick={() => onExecuteWorkflow && onExecuteWorkflow(false)}
              leftIcon={<Play className="w-3.5 h-3.5" />}
            >
              Route Document
            </Button>
          </div>
        ) : (
          <>
            {/* Status & Queue Summary */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 p-3.5 rounded-xl bg-surface-950/70 border border-slate-800/80">
              <div className="space-y-1">
                <span className="text-[10px] uppercase tracking-wider font-mono text-slate-400 block">
                  Assigned Queue
                </span>
                <WorkflowQueueBadge queue={workflow.assigned_queue} size="sm" />
              </div>

              <div className="space-y-1 sm:text-right">
                <span className="text-[10px] uppercase tracking-wider font-mono text-slate-400 block">
                  Workflow Status
                </span>
                <div className="flex sm:justify-end">
                  <WorkflowStatusBadge status={workflow.workflow_status} size="sm" />
                </div>
              </div>
            </div>

            {/* Routing Reason */}
            {workflow.routing_reason && (
              <div className="p-3 rounded-xl bg-surface-950/60 border border-slate-800/80 space-y-1">
                <span className="text-[10px] uppercase tracking-wider font-mono text-slate-400">
                  Routing Rationale
                </span>
                <p className="text-xs text-slate-200 leading-relaxed">{workflow.routing_reason}</p>
              </div>
            )}

            {/* Rejection Reason Banner */}
            {workflow.workflow_status === 'rejected' && workflow.rejection_reason && (
              <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 flex items-start gap-2.5">
                <XCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
                <div className="space-y-0.5">
                  <p className="text-xs font-semibold text-rose-300">Document Rejected</p>
                  <p className="text-[11px] text-rose-200/90">{workflow.rejection_reason}</p>
                </div>
              </div>
            )}

            {/* Awaiting Review Banner */}
            {workflow.workflow_status === 'awaiting_review' && (
              <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-start gap-2.5">
                <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                <div className="space-y-0.5">
                  <p className="text-xs font-semibold text-amber-300">Awaiting Human Decision</p>
                  <p className="text-[11px] text-amber-200/80">
                    Approve or reject this document below, or reassign it to another queue.
                  </p>
                </div>
              </div>
            )}

            {/* Action Strip based on Current Status */}
            <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800/80">
              <div className="flex flex-wrap items-center gap-2">
                {canApprove && (
                  <Button
                    size="xs"
                    variant="success"
                    isLoading={isUpdating}
                    onClick={() =>
                      handleTransition(
                        {
                          workflow_status: 'approved',
                          reason: 'Approved via human review workspace.',
                        },
                        'Document workflow approved.'
                      )
                    }
                    leftIcon={<ShieldCheck className="w-3.5 h-3.5" />}
                  >
                    Approve Workflow
                  </Button>
                )}

                {canComplete && (
                  <Button
                    size="xs"
                    variant="primary"
                    isLoading={isUpdating}
                    onClick={() =>
                      handleTransition(
                        {
                          workflow_status: 'completed',
                          reason: 'Workflow marked completed.',
                        },
                        'Workflow marked completed.'
                      )
                    }
                    leftIcon={<CheckCircle2 className="w-3.5 h-3.5" />}
                  >
                    Mark Completed
                  </Button>
                )}

                {canReject && (
                  <Button
                    size="xs"
                    variant="danger"
                    disabled={isUpdating}
                    onClick={() => setShowRejectBox(!showRejectBox)}
                    leftIcon={<XCircle className="w-3.5 h-3.5" />}
                  >
                    Reject
                  </Button>
                )}

                {canReopen && (
                  <Button
                    size="xs"
                    variant="outline"
                    isLoading={isUpdating}
                    onClick={() =>
                      handleTransition(
                        {
                          workflow_status: 'awaiting_review',
                          reason: 'Reopened for human review.',
                        },
                        'Workflow reopened for review.'
                      )
                    }
                    leftIcon={<RotateCcw className="w-3.5 h-3.5" />}
                  >
                    Reopen for Review
                  </Button>
                )}
              </div>

              {/* Queue Reassignment */}
              {status !== 'completed' && (
                <div className="flex items-center gap-2">
                  <select
                    aria-label="Reassign workflow queue"
                    value={selectedQueue}
                    onChange={(e) => setSelectedQueue(e.target.value)}
                    className="bg-surface-950 border border-slate-800 rounded-lg px-2.5 py-1 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500"
                  >
                    {WORKFLOW_QUEUES.map((q) => (
                      <option key={q} value={q}>
                        {q}
                      </option>
                    ))}
                  </select>
                  <Button
                    size="xs"
                    variant="outline"
                    isLoading={isUpdating}
                    disabled={selectedQueue === workflow.assigned_queue}
                    onClick={() =>
                      handleTransition(
                        {
                          assigned_queue: selectedQueue,
                          reason: `Queue reassigned to ${selectedQueue}.`,
                        },
                        `Moved to ${selectedQueue}.`
                      )
                    }
                  >
                    Assign Queue
                  </Button>
                </div>
              )}
            </div>

            {/* Rejection Reason Form */}
            {showRejectBox && (
              <div className="p-3 rounded-xl bg-surface-950 border border-rose-500/30 space-y-2">
                <label className="text-[11px] font-semibold text-rose-300 block">
                  Rejection Reason
                </label>
                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    type="text"
                    placeholder="Enter reason for rejecting this document..."
                    value={rejectionReason}
                    onChange={(e) => setRejectionReason(e.target.value)}
                    className="flex-1 bg-surface-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-white focus:outline-none focus:ring-1 focus:ring-rose-500"
                  />
                  <Button
                    size="xs"
                    variant="danger"
                    isLoading={isUpdating}
                    onClick={() =>
                      handleTransition(
                        {
                          workflow_status: 'rejected',
                          rejection_reason:
                            rejectionReason.trim() || 'Rejected during human review.',
                        },
                        'Document workflow rejected.'
                      )
                    }
                  >
                    Confirm Reject
                  </Button>
                </div>
              </div>
            )}

            {/* Workflow Audit History */}
            <div className="pt-3 border-t border-slate-800/80 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] uppercase tracking-wider font-mono text-slate-400 flex items-center gap-1.5">
                  <History className="w-3 h-3 text-brand-400" />
                  Workflow Audit History ({history.length})
                </span>
                {workflow.completed_at && (
                  <span className="text-[10px] font-mono text-emerald-400">
                    Completed: {new Date(workflow.completed_at).toLocaleString()}
                  </span>
                )}
              </div>

              {history.length === 0 ? (
                <p className="text-[11px] text-slate-400 italic">No workflow events recorded yet.</p>
              ) : (
                <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                  {history.map((item) => (
                    <div
                      key={item.id}
                      className="p-2.5 rounded-lg bg-surface-950/60 border border-slate-800/70 flex flex-col sm:flex-row sm:items-center justify-between gap-1.5 text-[11px]"
                    >
                      <div className="space-y-0.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-mono font-semibold text-brand-300">
                            {item.action}
                          </span>
                          <span className="text-slate-400">
                            {item.previous_status ? `${item.previous_status} → ` : ''}
                            <strong className="text-slate-200">{item.new_status}</strong>
                          </span>
                          {item.new_queue && (
                            <span className="text-[10px] font-mono text-slate-400">
                              [{item.new_queue}]
                            </span>
                          )}
                        </div>
                        {item.reason && <p className="text-slate-400">{item.reason}</p>}
                      </div>
                      <span className="text-[10px] font-mono text-slate-500 shrink-0">
                        {new Date(item.created_at).toLocaleString()}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </Card>
  );
}

