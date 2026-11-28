import React from 'react';
import { Link } from 'react-router-dom';
import { FileText, Cpu, Layers, ExternalLink, Sparkles, AlertTriangle, GitBranch } from 'lucide-react';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { DocumentTypeBadge } from '../classification/DocumentTypeBadge';
import { ConfidenceIndicator } from '../extraction/ConfidenceIndicator';
import { WorkflowStatusBadge, WorkflowQueueBadge } from '../workflows/WorkflowBadge';

export function DocumentRow({
  document,
  onProcess,
  onClassify,
  onRoute,
  onExtract,
  isProcessing = false,
  isClassifying = false,
  isRouting = false,
  isExtracting = false,
}) {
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
    <tr className="hover:bg-surface-850/60 transition-colors border-b border-slate-800/60">
      {/* File Info */}
      <td className="py-3 px-4">
        <div className="flex items-center gap-3">
          <div className="p-2 bg-surface-800/80 border border-slate-700/60 rounded-lg text-brand-400 shrink-0">
            <FileText className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <Link
              to={`/documents/${document.id}`}
              className="text-xs font-semibold text-slate-200 hover:text-brand-300 transition-colors block truncate max-w-[220px] sm:max-w-xs"
              title={document.filename}
            >
              {document.filename}
            </Link>
            <span className="text-[10px] text-slate-400 font-mono">ID: #{document.id}</span>
          </div>
        </div>
      </td>

      {/* Document Type & Classification Confidence */}
      <td className="py-3 px-4">
        <div className="flex flex-col items-start gap-1">
          <div className="flex items-center gap-1.5">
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
      <td className="py-3 px-4 text-xs font-mono text-slate-400">
        {formatFileSize(document.file_size)}
      </td>

      {/* Status & Workflow Queue */}
      <td className="py-3 px-4">
        <div className="flex flex-col items-start gap-1">
          {getStatusBadge(document.status)}
          {document.workflow_status && (
            <div className="flex flex-wrap items-center gap-1">
              <WorkflowStatusBadge status={document.workflow_status} size="xs" />
              <WorkflowQueueBadge queue={document.assigned_queue} size="xs" />
            </div>
          )}
        </div>
      </td>

      {/* Upload Date */}
      <td className="py-3 px-4 text-xs text-slate-400 whitespace-nowrap">
        {formatDate(document.created_at)}
      </td>

      {/* Actions */}
      <td className="py-3 px-4 text-right">
        <div className="flex items-center justify-end gap-1.5">
          {/* Process Button */}
          {document.status === 'uploaded' && (
            <Button
              size="xs"
              variant="secondary"
              isLoading={isProcessing}
              onClick={() => onProcess && onProcess(document.id)}
              leftIcon={<Cpu className="w-3 h-3 text-amber-400" />}
            >
              Process
            </Button>
          )}

          {/* Classify Button */}
          {document.status === 'completed' && onClassify && (
            <Button
              size="xs"
              variant="outline"
              isLoading={isClassifying}
              onClick={() => onClassify(document.id)}
              leftIcon={<Sparkles className="w-3 h-3 text-purple-400" />}
              title={
                document.classification_confidence !== null && document.classification_confidence !== undefined
                  ? 'Re-classify document'
                  : 'Classify document'
              }
            >
              {document.classification_confidence !== null && document.classification_confidence !== undefined
                ? 'Re-classify'
                : 'Classify'}
            </Button>
          )}

          {/* Route Workflow Button */}
          {document.status === 'completed' && onRoute && (
            <Button
              size="xs"
              variant="outline"
              isLoading={isRouting}
              onClick={() => onRoute(document.id)}
              leftIcon={<GitBranch className="w-3 h-3 text-emerald-400" />}
              title={document.workflow_status ? 'Re-evaluate workflow routing' : 'Route document into workflow'}
            >
              {document.workflow_status ? 'Re-route' : 'Route'}
            </Button>
          )}

          {/* Extract Fields Button */}
          {document.status === 'completed' && (
            <Button
              size="xs"
              variant="outline"
              isLoading={isExtracting}
              onClick={() => onExtract && onExtract(document.id)}
              leftIcon={<Layers className="w-3 h-3 text-brand-400" />}
            >
              Extract
            </Button>
          )}

          {/* Inspect Link */}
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
