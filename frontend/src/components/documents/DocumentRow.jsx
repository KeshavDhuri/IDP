import React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  FileText,
  Cpu,
  Layers,
  ExternalLink,
  AlertTriangle,
  GitBranch,
  Pencil,
  Archive,
  ArchiveRestore,
  Trash2,
  Tags,
} from 'lucide-react';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { ActionMenu } from '../ui/ActionMenu';
import { DocumentTypeBadge } from '../classification/DocumentTypeBadge';
import { ConfidenceIndicator } from '../extraction/ConfidenceIndicator';
import { WorkflowStatusBadge } from '../workflows/WorkflowBadge';

const ACTIVE_JOB_STATES = new Set(['queued', 'running', 'retry_scheduled', 'cancelling']);

/**
 * Safely splits plain text and highlights matching terms as React text nodes (no HTML injection).
 */
export function HighlightText({ text, terms = [] }) {
  const source = text || '';
  const cleanTerms = (terms || []).filter((t) => typeof t === 'string' && t.trim().length > 0);
  if (!source || cleanTerms.length === 0) {
    return <span>{source}</span>;
  }

  const escaped = cleanTerms
    .map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .sort((a, b) => b.length - a.length);
  if (escaped.length === 0) {
    return <span>{source}</span>;
  }

  const regex = new RegExp(`(${escaped.join('|')})`, 'gi');
  const parts = source.split(regex);
  const lowerSet = new Set(cleanTerms.map((t) => t.toLowerCase()));

  return (
    <span>
      {parts.map((part, idx) =>
        lowerSet.has(part.toLowerCase()) ? (
          <mark
            key={idx}
            className="bg-status-warning-bg text-status-warning rounded px-0.5 font-semibold"
          >
            {part}
          </mark>
        ) : (
          <React.Fragment key={idx}>{part}</React.Fragment>
        )
      )}
    </span>
  );
}

export function DocumentRow({
  document,
  isSelected = false,
  onToggleSelect,
  onProcess,
  onClassify,
  onRoute,
  onExtract,
  onRename,
  onArchive,
  onRestore,
  onDelete,
  isProcessing = false,
  isClassifying = false,
  isRouting = false,
  isExtracting = false,
  isMutating = false,
  layout = 'table',
}) {
  const navigate = useNavigate();
  const effectiveName = document.effective_name || document.display_name || document.filename;
  const hasActiveJob = ACTIVE_JOB_STATES.has(document.latest_job_status);
  const highlightTerms = document.search_match?.matched_terms || [];

  const getStatusBadge = (status) => {
    switch (status) {
      case 'completed':
        return <Badge variant="success" size="xs" dot>Completed</Badge>;
      case 'processing':
        return <Badge variant="warning" size="xs" dot>Processing</Badge>;
      case 'failed':
        return <Badge variant="danger" size="xs" dot>Failed</Badge>;
      case 'uploaded':
      default:
        return <Badge variant="default" size="xs" dot>Uploaded</Badge>;
    }
  };

  const formatFileSize = (bytes) => {
    if (!bytes) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
  };

  const formatDate = (dateStr) => {
    if (!dateStr) return 'N/A';
    const d = new Date(dateStr);
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
  };

  // Build overflow menu items preserving every secondary action & permission guard
  const menuItems = [
    {
      id: 'open',
      label: 'View Details',
      icon: <ExternalLink className="w-3.5 h-3.5" />,
      onClick: () => navigate(`/documents/${document.id}`),
    },
  ];

  if (!document.is_archived && document.status === 'uploaded' && onProcess) {
    menuItems.push({
      id: 'process',
      label: isProcessing ? 'Queueing...' : 'Process Document',
      icon: <Cpu className="w-3.5 h-3.5" />,
      disabled: hasActiveJob || isMutating || isProcessing,
      onClick: () => onProcess(document.id),
    });
  }

  if (!document.is_archived && document.status === 'completed') {
    if (onClassify) {
      menuItems.push({
        id: 'classify',
        label:
          document.classification_confidence !== null && document.classification_confidence !== undefined
            ? isClassifying ? 'Classifying...' : 'Re-classify'
            : isClassifying ? 'Classifying...' : 'Classify',
        icon: <Tags className="w-3.5 h-3.5" />,
        disabled: hasActiveJob || isMutating || isClassifying,
        onClick: () => onClassify(document.id),
      });
    }
    if (onRoute) {
      menuItems.push({
        id: 'route',
        label: document.workflow_status
          ? isRouting ? 'Routing...' : 'Re-route'
          : isRouting ? 'Routing...' : 'Route Workflow',
        icon: <GitBranch className="w-3.5 h-3.5" />,
        disabled: hasActiveJob || isMutating || isRouting,
        onClick: () => onRoute(document.id),
      });
    }
    if (onExtract) {
      menuItems.push({
        id: 'extract',
        label: isExtracting ? 'Extracting...' : 'Extract Fields',
        icon: <Layers className="w-3.5 h-3.5" />,
        disabled: hasActiveJob || isMutating || isExtracting,
        onClick: () => onExtract(document.id),
      });
    }
  }

  if (onRename || onArchive || onRestore || onDelete) {
    menuItems.push({ divider: true });
  }

  if (onRename) {
    menuItems.push({
      id: 'rename',
      label: 'Rename',
      icon: <Pencil className="w-3.5 h-3.5" />,
      disabled: isMutating,
      onClick: () => onRename(document),
    });
  }

  if (!document.is_archived && onArchive) {
    menuItems.push({
      id: 'archive',
      label: 'Archive',
      icon: <Archive className="w-3.5 h-3.5" />,
      disabled: hasActiveJob || isMutating,
      onClick: () => onArchive(document),
    });
  }

  if (document.is_archived && onRestore) {
    menuItems.push({
      id: 'restore',
      label: 'Restore',
      icon: <ArchiveRestore className="w-3.5 h-3.5" />,
      disabled: isMutating,
      onClick: () => onRestore(document),
    });
  }

  if (onDelete) {
    menuItems.push({
      id: 'delete',
      label: 'Delete Permanently',
      icon: <Trash2 className="w-3.5 h-3.5" />,
      variant: 'danger',
      disabled: hasActiveJob || isMutating,
      onClick: () => onDelete(document),
    });
  }

  const primaryAction = !document.is_archived && document.status === 'uploaded' && onProcess ? (
    <Button
      size="xs"
      variant="secondary"
      disabled={hasActiveJob || isMutating}
      isLoading={isProcessing}
      onClick={() => onProcess(document.id)}
      title={hasActiveJob ? 'Active background job already running' : 'Submit processing job'}
    >
      Process
    </Button>
  ) : (
    <Link to={`/documents/${document.id}`}>
      <Button size="xs" variant="outline">
        Review
      </Button>
    </Link>
  );

  if (layout === 'card') {
    return (
      <article
        className={`p-3.5 space-y-2.5 ${
          document.is_archived
            ? 'bg-subtle/70 opacity-90'
            : isSelected
              ? 'bg-subtle'
              : 'bg-panel'
        }`}
      >
        {/* Top Row: Checkbox + Filename + Archive Badge */}
        <div className="flex items-start gap-2.5 min-w-0">
          <input
            type="checkbox"
            checked={isSelected}
            onChange={() => onToggleSelect && onToggleSelect(document.id)}
            aria-label={`Select document ${effectiveName}`}
            className="mt-1 rounded border-edge-strong bg-panel text-accent focus:ring-accent-secondary cursor-pointer shrink-0"
          />
          <FileText className="w-4 h-4 text-accent shrink-0 mt-0.5" aria-hidden="true" />
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-1.5 min-w-0">
              <Link
                to={`/documents/${document.id}`}
                className="text-xs font-semibold text-ink hover:text-accent hover:underline break-all"
                title={effectiveName}
              >
                <HighlightText text={effectiveName} terms={highlightTerms} />
              </Link>
              {document.is_archived && (
                <Badge variant="default" size="xs">Archived</Badge>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-ink-muted font-mono tabular-nums">
              <span>#{document.id}</span>
              {document.extraction_method && <span>{document.extraction_method}</span>}
              {document.fields_count > 0 && (
                <span>
                  {document.fields_count} fields
                  {document.fields_needing_review_count > 0 && (
                    <span className="text-status-warning font-semibold ml-1">
                      ({document.fields_needing_review_count} rev)
                    </span>
                  )}
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Status, Classification, Confidence & Workflow */}
        <div className="flex flex-wrap items-center gap-1.5 pl-6">
          <DocumentTypeBadge documentType={document.document_type} size="xs" />
          {document.classification_confidence !== null && document.classification_confidence !== undefined && (
            <ConfidenceIndicator score={document.classification_confidence} />
          )}
          {getStatusBadge(document.status)}
          {document.workflow_status && (
            <WorkflowStatusBadge status={document.workflow_status} size="xs" />
          )}
          {document.classification_needs_review && (
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-status-warning">
              <AlertTriangle className="w-3 h-3 shrink-0" aria-hidden="true" />
              <span>Class Review</span>
            </span>
          )}
        </div>

        {document.search_match?.snippet && (
          <div className="ml-6 p-2 rounded bg-subtle border border-edge text-[11px] text-ink-secondary">
            <p className="line-clamp-2 break-words">
              <HighlightText text={document.search_match.snippet} terms={highlightTerms} />
            </p>
          </div>
        )}

        {/* Footer: Size/Date + Essential Actions */}
        <div className="flex items-center justify-between gap-2 pl-6 pt-1 border-t border-edge/60">
          <span className="text-[11px] font-mono tabular-nums text-ink-muted">
            {formatFileSize(document.file_size)} · {formatDate(document.created_at)}
          </span>
          <div className="inline-flex items-center gap-1.5 shrink-0">
            {primaryAction}
            <ActionMenu
              triggerLabel={`More actions for ${effectiveName}`}
              items={menuItems}
            />
          </div>
        </div>
      </article>
    );
  }

  return (
    <tr
      className={`border-b border-edge ${
        document.is_archived
          ? 'bg-subtle/70 opacity-85 hover:bg-hover/60'
          : isSelected
            ? 'bg-subtle hover:bg-hover'
            : 'hover:bg-subtle'
      }`}
    >
      {/* Selection Checkbox */}
      <td className="py-2.5 pl-4 pr-2 w-8 align-middle">
        <input
          type="checkbox"
          checked={isSelected}
          onChange={() => onToggleSelect && onToggleSelect(document.id)}
          aria-label={`Select document ${effectiveName}`}
          className="rounded border-edge-strong bg-panel text-accent focus:ring-accent-secondary cursor-pointer"
        />
      </td>

      {/* File Info & Search Evidence */}
      <td className="py-2.5 px-3 align-middle">
        <div className="flex items-start gap-2 min-w-0">
          <FileText className="w-4 h-4 text-accent shrink-0 mt-0.5" aria-hidden="true" />
          <div className="min-w-0 space-y-0.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <Link
                to={`/documents/${document.id}`}
                className="text-xs font-semibold text-ink hover:text-accent hover:underline truncate max-w-[220px] sm:max-w-xs"
                title={effectiveName}
              >
                <HighlightText text={effectiveName} terms={highlightTerms} />
              </Link>
              {document.is_archived && (
                <Badge variant="default" size="xs">Archived</Badge>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-ink-muted font-mono tabular-nums">
              <span>#{document.id}</span>
              {document.display_name && document.display_name !== document.filename && (
                <span className="truncate max-w-[150px]" title={`Original: ${document.filename}`}>
                  orig: {document.filename}
                </span>
              )}
              {document.extraction_method && <span>{document.extraction_method}</span>}
              {document.fields_count > 0 && (
                <span>
                  {document.fields_count} fields
                  {document.fields_needing_review_count > 0 && (
                    <span className="text-status-warning font-semibold ml-1">
                      ({document.fields_needing_review_count} rev)
                    </span>
                  )}
                </span>
              )}
            </div>

            {document.search_match?.snippet && (
              <div className="mt-1 p-1.5 rounded bg-subtle border border-edge text-[11px] text-ink-secondary max-w-md">
                <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-mono text-ink-muted mb-0.5">
                  <span className="uppercase text-accent font-semibold">
                    {document.search_match.matched_source.replace(/_/g, ' ')}
                  </span>
                  {document.search_match.matched_field_name && (
                    <span>• {document.search_match.matched_field_name}</span>
                  )}
                  {document.search_match.source_page !== null &&
                    document.search_match.source_page !== undefined && (
                      <span>• Page {document.search_match.source_page}</span>
                    )}
                </div>
                <p className="line-clamp-2 break-words">
                  <HighlightText text={document.search_match.snippet} terms={highlightTerms} />
                </p>
              </div>
            )}
          </div>
        </div>
      </td>

      {/* Classification & Confidence (distinct from workflow approval) */}
      <td className="py-2.5 px-3 align-middle whitespace-nowrap">
        <div className="flex flex-col items-start gap-1">
          <div className="flex items-center gap-1.5">
            <DocumentTypeBadge documentType={document.document_type} size="xs" />
            {document.classification_needs_review && (
              <span
                className="inline-flex items-center gap-1 text-[11px] font-medium text-status-warning"
                title="Low classification confidence — review recommended"
              >
                <AlertTriangle className="w-3 h-3 shrink-0" aria-hidden="true" />
                <span>Review</span>
              </span>
            )}
            {document.is_classification_reviewed && (
              <span className="text-[11px] font-semibold text-status-success">Verified</span>
            )}
          </div>
          {document.classification_confidence !== null && document.classification_confidence !== undefined ? (
            <ConfidenceIndicator score={document.classification_confidence} />
          ) : (
            <span className="text-[11px] font-mono text-ink-muted">Unclassified</span>
          )}
        </div>
      </td>

      {/* Processing & Workflow Approval */}
      <td className="py-2.5 px-3 align-middle whitespace-nowrap">
        <div className="flex flex-col items-start gap-1">
          <div className="flex items-center gap-1.5">
            {getStatusBadge(document.status)}
            {document.latest_job_id && (
              <span
                className={`text-[11px] font-mono tabular-nums ${
                  hasActiveJob
                    ? 'text-accent font-semibold'
                    : document.latest_job_status === 'failed'
                      ? 'text-status-danger font-semibold'
                      : 'text-ink-muted'
                }`}
                title={`Latest Job #${document.latest_job_id}: ${document.latest_job_status}`}
              >
                Job #{document.latest_job_id}: {document.latest_job_status}
                {hasActiveJob && document.latest_job_progress !== null && document.latest_job_progress !== undefined
                  ? ` (${document.latest_job_progress}%)`
                  : ''}
              </span>
            )}
          </div>
          {document.workflow_status && (
            <div className="flex items-center gap-1.5">
              <WorkflowStatusBadge status={document.workflow_status} size="xs" />
              {document.assigned_queue && (
                <span className="text-[11px] text-ink-muted truncate max-w-[160px]" title={document.assigned_queue}>
                  {document.assigned_queue}
                </span>
              )}
            </div>
          )}
        </div>
      </td>

      {/* File Size */}
      <td className="py-2.5 px-3 text-right text-xs font-mono tabular-nums text-ink-secondary align-middle whitespace-nowrap">
        {formatFileSize(document.file_size)}
      </td>

      {/* Upload Date */}
      <td className="py-2.5 px-3 text-xs font-mono tabular-nums text-ink-muted whitespace-nowrap align-middle">
        {formatDate(document.created_at)}
      </td>

      {/* Contextual Primary Action + Overflow Menu */}
      <td className="py-2.5 px-4 text-right align-middle whitespace-nowrap">
        <div className="inline-flex items-center justify-end gap-1.5">
          {primaryAction}
          <ActionMenu
            triggerLabel={`More actions for ${effectiveName}`}
            items={menuItems}
          />
        </div>
      </td>
    </tr>
  );
}
