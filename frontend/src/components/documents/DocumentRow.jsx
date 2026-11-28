import React from 'react';
import { Link } from 'react-router-dom';
import {
  FileText,
  Cpu,
  Layers,
  ExternalLink,
  Sparkles,
  AlertTriangle,
  GitBranch,
  Pencil,
  Archive,
  ArchiveRestore,
  Trash2,
} from 'lucide-react';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { DocumentTypeBadge } from '../classification/DocumentTypeBadge';
import { ConfidenceIndicator } from '../extraction/ConfidenceIndicator';
import { WorkflowStatusBadge, WorkflowQueueBadge } from '../workflows/WorkflowBadge';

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
            className="bg-amber-400/25 text-amber-200 rounded px-0.5 font-semibold"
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
}) {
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

  return (
    <tr
      className={`transition-colors border-b border-slate-800/60 ${
        document.is_archived
          ? 'bg-surface-950/60 opacity-85 hover:bg-surface-900/80'
          : isSelected
          ? 'bg-brand-500/5 hover:bg-brand-500/10'
          : 'hover:bg-surface-850/60'
      }`}
    >
      {/* Selection Checkbox */}
      <td className="py-3 pl-4 pr-2 w-8 align-top pt-3.5">
        <input
          type="checkbox"
          checked={isSelected}
          onChange={() => onToggleSelect && onToggleSelect(document.id)}
          aria-label={`Select document ${effectiveName}`}
          className="rounded border-slate-700 bg-surface-950 text-brand-500 focus:ring-brand-500 cursor-pointer"
        />
      </td>

      {/* File Info & Search Evidence */}
      <td className="py-3 px-3 align-top">
        <div className="flex items-start gap-2.5">
          <div className="p-2 bg-surface-800/80 border border-slate-700/60 rounded-lg text-brand-400 shrink-0 mt-0.5">
            <FileText className="w-4 h-4" />
          </div>
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <Link
                to={`/documents/${document.id}`}
                className="text-xs font-semibold text-slate-200 hover:text-brand-300 transition-colors truncate max-w-[230px] sm:max-w-xs"
                title={effectiveName}
              >
                <HighlightText text={effectiveName} terms={highlightTerms} />
              </Link>
              {document.is_archived && (
                <Badge variant="default" size="xs">Archived</Badge>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2 text-[10px] text-slate-400 font-mono">
              <span>#{document.id}</span>
              {document.display_name && document.display_name !== document.filename && (
                <span className="truncate max-w-[160px]" title={`Original: ${document.filename}`}>
                  orig: {document.filename}
                </span>
              )}
              {document.extraction_method && (
                <span className="text-slate-500">{document.extraction_method}</span>
              )}
              {document.fields_count > 0 && (
                <span className="text-slate-400">
                  {document.fields_count} fields
                  {document.fields_needing_review_count > 0 && (
                    <span className="text-amber-400 ml-1">
                      ({document.fields_needing_review_count} rev)
                    </span>
                  )}
                </span>
              )}
            </div>

            {document.search_match?.snippet && (
              <div className="mt-1 p-1.5 rounded-md bg-surface-950/90 border border-slate-800/90 text-[11px] text-slate-300 max-w-md">
                <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono text-slate-400 mb-0.5">
                  <span className="uppercase text-brand-300">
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

      {/* Document Type & Classification Confidence */}
      <td className="py-3 px-3 align-top">
        <div className="flex flex-col items-start gap-1">
          <div className="flex flex-wrap items-center gap-1">
            <DocumentTypeBadge documentType={document.document_type} size="xs" />
            {document.classification_needs_review && (
              <Badge variant="warning" size="xs" title="Low classification confidence — review recommended">
                <AlertTriangle className="w-3 h-3 shrink-0" />
                <span>Review</span>
              </Badge>
            )}
            {document.is_classification_reviewed && (
              <Badge variant="success" size="xs">Verified</Badge>
            )}
          </div>
          {document.classification_confidence !== null && document.classification_confidence !== undefined ? (
            <ConfidenceIndicator score={document.classification_confidence} />
          ) : (
            <span className="text-[10px] font-mono text-slate-400">Unclassified</span>
          )}
        </div>
      </td>

      {/* File Size */}
      <td className="py-3 px-3 text-xs font-mono text-slate-400 align-top whitespace-nowrap">
        {formatFileSize(document.file_size)}
      </td>

      {/* Status, Job & Workflow Queue */}
      <td className="py-3 px-3 align-top">
        <div className="flex flex-col items-start gap-1">
          <div className="flex flex-wrap items-center gap-1">
            {getStatusBadge(document.status)}
            {document.latest_job_id && (
              <Badge
                variant={
                  hasActiveJob
                    ? 'brand'
                    : document.latest_job_status === 'failed'
                    ? 'danger'
                    : 'default'
                }
                size="xs"
                title={`Latest Job #${document.latest_job_id}: ${document.latest_job_status}`}
              >
                Job #{document.latest_job_id}: {document.latest_job_status}
                {hasActiveJob && document.latest_job_progress !== null && document.latest_job_progress !== undefined
                  ? ` (${document.latest_job_progress}%)`
                  : ''}
              </Badge>
            )}
          </div>
          {document.workflow_status && (
            <div className="flex flex-wrap items-center gap-1">
              <WorkflowStatusBadge status={document.workflow_status} size="xs" />
              <WorkflowQueueBadge queue={document.assigned_queue} size="xs" />
            </div>
          )}
        </div>
      </td>

      {/* Upload Date */}
      <td className="py-3 px-3 text-xs text-slate-400 whitespace-nowrap align-top">
        {formatDate(document.created_at)}
      </td>

      {/* Actions */}
      <td className="py-3 px-4 text-right align-top">
        <div className="flex items-center justify-end gap-1 flex-wrap">
          {!document.is_archived && document.status === 'uploaded' && onProcess && (
            <Button
              size="xs"
              variant="secondary"
              disabled={hasActiveJob || isMutating}
              isLoading={isProcessing}
              onClick={() => onProcess(document.id)}
              leftIcon={<Cpu className="w-3 h-3 text-amber-400" />}
              title={hasActiveJob ? 'Active background job already running' : 'Submit processing job'}
            >
              Process
            </Button>
          )}

          {!document.is_archived && document.status === 'completed' && onClassify && (
            <Button
              size="xs"
              variant="outline"
              disabled={hasActiveJob || isMutating}
              isLoading={isClassifying}
              onClick={() => onClassify(document.id)}
              leftIcon={<Sparkles className="w-3 h-3 text-purple-400" />}
              title={hasActiveJob ? 'Blocked while background job active' : 'Classify document'}
            >
              {document.classification_confidence !== null && document.classification_confidence !== undefined
                ? 'Re-classify'
                : 'Classify'}
            </Button>
          )}

          {!document.is_archived && document.status === 'completed' && onRoute && (
            <Button
              size="xs"
              variant="outline"
              disabled={hasActiveJob || isMutating}
              isLoading={isRouting}
              onClick={() => onRoute(document.id)}
              leftIcon={<GitBranch className="w-3 h-3 text-emerald-400" />}
              title={document.workflow_status ? 'Re-evaluate workflow routing' : 'Route document'}
            >
              {document.workflow_status ? 'Re-route' : 'Route'}
            </Button>
          )}

          {!document.is_archived && document.status === 'completed' && onExtract && (
            <Button
              size="xs"
              variant="outline"
              disabled={hasActiveJob || isMutating}
              isLoading={isExtracting}
              onClick={() => onExtract(document.id)}
              leftIcon={<Layers className="w-3 h-3 text-brand-400" />}
            >
              Extract
            </Button>
          )}

          {onRename && (
            <Button
              size="xs"
              variant="ghost"
              disabled={isMutating}
              onClick={() => onRename(document)}
              title="Rename document display name"
            >
              <Pencil className="w-3.5 h-3.5 text-slate-400" />
            </Button>
          )}

          {!document.is_archived && onArchive && (
            <Button
              size="xs"
              variant="ghost"
              disabled={hasActiveJob || isMutating}
              onClick={() => onArchive(document)}
              title={hasActiveJob ? 'Cannot archive while active job runs' : 'Archive document'}
            >
              <Archive className="w-3.5 h-3.5 text-slate-400" />
            </Button>
          )}

          {document.is_archived && onRestore && (
            <Button
              size="xs"
              variant="outline"
              disabled={isMutating}
              onClick={() => onRestore(document)}
              leftIcon={<ArchiveRestore className="w-3 h-3 text-emerald-400" />}
              title="Restore document to active repository"
            >
              Restore
            </Button>
          )}

          {onDelete && (
            <Button
              size="xs"
              variant="ghost"
              disabled={hasActiveJob || isMutating}
              onClick={() => onDelete(document)}
              title={hasActiveJob ? 'Cannot delete while active job runs' : 'Delete document permanently'}
            >
              <Trash2 className="w-3.5 h-3.5 text-rose-400" />
            </Button>
          )}

          <Link to={`/documents/${document.id}`}>
            <Button size="xs" variant="ghost" title="View Details">
              <ExternalLink className="w-3.5 h-3.5" />
            </Button>
          </Link>
        </div>
      </td>
    </tr>
  );
}
