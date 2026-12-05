import React, { useState, useEffect } from 'react';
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
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { WorkflowStatusBadge, WorkflowQueueBadge, WORKFLOW_QUEUES } from './WorkflowBadge';
import { workflowsApi } from '../../services/api';
import { useToast } from '../../context/ToastContext';
import { extractApiErrorMessage } from '../../utils/errorMessage';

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

  useEffect(() => {
    if (workflow?.assigned_queue) {
      setSelectedQueue(workflow.assigned_queue);
    }
  }, [workflow?.assigned_queue]);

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
      const msg = extractApiErrorMessage(err, 'Workflow update failed.');
      toast.error(msg);
    } finally {
      setIsUpdating(false);
    }
  };

  return (
    <section className="bg-panel border border-edge rounded-lg overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-edge bg-subtle flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <GitBranch className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-ink">Workflow Automation &amp; Routing</h2>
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
      <div className="p-4 space-y-3.5">
        {!workflow ? (
          <div className="p-3.5 rounded-md bg-subtle border border-edge flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
            <div className="flex items-start gap-2.5">
              <Info className="w-4 h-4 text-ink-muted shrink-0 mt-0.5" aria-hidden="true" />
              <div className="space-y-0.5">
                <p className="text-xs font-semibold text-ink">No workflow initialized yet</p>
                <p className="text-[11px] text-ink-muted">
                  Evaluate extraction, classification, and review rules to assign a workflow queue.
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
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 py-2.5 border-y border-edge">
              <div className="space-y-1">
                <span className="text-[11px] uppercase tracking-wider font-mono text-ink-muted block">
                  Assigned Queue
                </span>
                <WorkflowQueueBadge queue={workflow.assigned_queue} size="sm" />
              </div>

              <div className="space-y-1 sm:text-right">
                <span className="text-[11px] uppercase tracking-wider font-mono text-ink-muted block">
                  Workflow Status
                </span>
                <div className="flex sm:justify-end">
                  <WorkflowStatusBadge status={workflow.workflow_status} size="sm" />
                </div>
              </div>
            </div>

            {/* Routing Reason */}
            {workflow.routing_reason && (
              <div className="py-2 border-b border-edge space-y-1">
                <span className="text-xs uppercase tracking-wider font-mono text-ink-muted block">
                  Routing Rationale
                </span>
                <p className="text-xs text-ink-secondary leading-relaxed">{workflow.routing_reason}</p>
              </div>
            )}

            {/* Rejection Reason Banner */}
            {workflow.workflow_status === 'rejected' && workflow.rejection_reason && (
              <div
                role="alert"
                className="p-3 rounded-md bg-status-danger-bg border border-status-danger/30 flex items-start gap-2.5"
              >
                <XCircle className="w-4 h-4 text-status-danger shrink-0 mt-0.5" aria-hidden="true" />
                <div className="space-y-0.5">
                  <p className="text-xs font-semibold text-status-danger">Document Rejected</p>
                  <p className="text-[11px] text-ink-secondary">{workflow.rejection_reason}</p>
                </div>
              </div>
            )}

            {/* Awaiting Review Banner */}
            {workflow.workflow_status === 'awaiting_review' && (
              <div className="p-3 rounded-md bg-status-warning-bg border border-status-warning/30 flex items-start gap-2.5">
                <AlertTriangle className="w-4 h-4 text-status-warning shrink-0 mt-0.5" aria-hidden="true" />
                <div className="space-y-0.5">
                  <p className="text-xs font-semibold text-status-warning">Awaiting Human Decision</p>
                  <p className="text-[11px] text-ink-secondary">
                    Approve or reject this document below, or reassign it to another queue.
                  </p>
                </div>
              </div>
            )}

            {/* Action Strip based on Current Status */}
            <div className="flex flex-wrap items-center justify-between gap-2.5 pt-3 border-t border-edge">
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
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Reassign workflow queue"
                    value={selectedQueue}
                    onChange={(e) => setSelectedQueue(e.target.value)}
                    className="bg-panel border border-edge-strong/70 rounded-md px-2.5 py-1.5 text-xs text-ink focus:outline-none focus:ring-2 focus:ring-accent-secondary"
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
              <div className="p-3 rounded-md bg-status-danger-bg border border-status-danger/30 space-y-2">
                <label
                  htmlFor="workflow-rejection-reason"
                  className="text-xs font-semibold text-status-danger block"
                >
                  Rejection Reason
                </label>
                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    id="workflow-rejection-reason"
                    type="text"
                    placeholder="Enter reason for rejecting this document..."
                    value={rejectionReason}
                    onChange={(e) => setRejectionReason(e.target.value)}
                    className="flex-1 bg-panel border border-edge-strong/70 rounded-md px-3 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:ring-2 focus:ring-accent-secondary"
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
            <div className="pt-3 border-t border-edge space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[11px] uppercase tracking-wider font-mono text-ink-muted flex items-center gap-1.5">
                  <History className="w-3 h-3 text-accent" aria-hidden="true" />
                  Workflow Audit History ({history.length})
                </span>
                {workflow.completed_at && (
                  <span className="text-[11px] font-mono text-status-success tabular-nums">
                    Completed: {new Date(workflow.completed_at).toLocaleString()}
                  </span>
                )}
              </div>

              {history.length === 0 ? (
                <p className="text-xs text-ink-muted italic">No workflow events recorded yet.</p>
              ) : (
                <div className="border-t border-b border-edge divide-y divide-edge max-h-48 overflow-y-auto">
                  {history.map((item) => (
                    <div
                      key={item.id}
                      className="px-2 py-2 bg-panel flex flex-col sm:flex-row sm:items-center justify-between gap-1 text-xs"
                    >
                      <div className="space-y-0.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-mono font-semibold text-accent-secondary">
                            {item.action}
                          </span>
                          <span className="text-ink-muted">
                            {item.previous_status ? `${item.previous_status} → ` : ''}
                            <strong className="text-ink">{item.new_status}</strong>
                          </span>
                          {item.new_queue && (
                            <span className="text-[11px] font-mono text-ink-muted">
                              [{item.new_queue}]
                            </span>
                          )}
                        </div>
                        {item.reason && <p className="text-ink-secondary">{item.reason}</p>}
                      </div>
                      <span className="text-[11px] font-mono text-ink-muted tabular-nums shrink-0">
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
    </section>
  );
}

