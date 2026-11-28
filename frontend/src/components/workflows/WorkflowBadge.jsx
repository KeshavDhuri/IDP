import React from 'react';
import {
  Clock,
  Loader2,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  ShieldCheck,
  AlertCircle,
  GitBranch,
} from 'lucide-react';
import { Badge } from '../ui/Badge';

export const WORKFLOW_STATUS_META = {
  pending: { label: 'Pending', variant: 'default', icon: Clock },
  processing: { label: 'Processing', variant: 'info', icon: Loader2 },
  awaiting_review: { label: 'Awaiting Review', variant: 'warning', icon: AlertTriangle },
  approved: { label: 'Approved', variant: 'brand', icon: ShieldCheck },
  rejected: { label: 'Rejected', variant: 'danger', icon: XCircle },
  completed: { label: 'Completed', variant: 'success', icon: CheckCircle2 },
  failed: { label: 'Failed', variant: 'danger', icon: AlertCircle },
};

export const WORKFLOW_QUEUES = [
  'Resume Processing',
  'Invoice Processing',
  'Receipt Processing',
  'Financial Document Review',
  'Identity Verification',
  'Academic Verification',
  'Legal Review',
  'Manual Review',
  'Human Review',
  'Processing Errors',
];

export function WorkflowStatusBadge({ status, size = 'xs', showIcon = true }) {
  const key = (status || 'pending').toLowerCase();
  const meta = WORKFLOW_STATUS_META[key] || WORKFLOW_STATUS_META.pending;
  const Icon = meta.icon;

  return (
    <Badge variant={meta.variant} size={size}>
      {showIcon && <Icon className="w-3 h-3 shrink-0" />}
      <span>{meta.label}</span>
    </Badge>
  );
}

export function WorkflowQueueBadge({ queue, size = 'xs' }) {
  if (!queue) {
    return <span className="text-[10px] font-mono text-slate-500">Unassigned</span>;
  }

  const isReviewQueue =
    queue.includes('Review') || queue.includes('Verification');
  const isErrorQueue = queue.includes('Error');
  const variant = isErrorQueue ? 'danger' : isReviewQueue ? 'warning' : 'purple';

  return (
    <Badge variant={variant} size={size}>
      <GitBranch className="w-3 h-3 shrink-0" />
      <span>{queue}</span>
    </Badge>
  );
}

