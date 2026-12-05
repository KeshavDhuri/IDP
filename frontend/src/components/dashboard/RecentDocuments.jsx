import React from 'react';
import { Link } from 'react-router-dom';
import { FileText, ArrowRight, AlertTriangle } from 'lucide-react';
import { Card } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { SkeletonTableRow } from '../ui/Skeleton';
import { getCategoryMeta } from '../classification/DocumentTypeBadge';
import { WorkflowStatusBadge } from '../workflows/WorkflowBadge';

export function RecentDocuments({ documents = [], isLoading = false }) {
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
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  };

  return (
    <Card className="p-0 overflow-hidden">
      <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-ink">Recent Documents</h2>
          <p className="text-xs text-ink-muted">Latest files ingested into the processing pipeline</p>
        </div>
        <Link to="/documents">
          <Button variant="outline" size="xs" rightIcon={<ArrowRight className="w-3.5 h-3.5" />}>
            View All
          </Button>
        </Link>
      </div>

      <div className="overflow-x-auto">
        {isLoading ? (
          <table className="w-full text-left text-xs border-collapse" aria-busy="true">
            <tbody>
              <SkeletonTableRow columns={6} />
              <SkeletonTableRow columns={6} />
              <SkeletonTableRow columns={6} />
            </tbody>
          </table>
        ) : documents.length === 0 ? (
          <div className="p-8 text-center space-y-3">
            <FileText className="w-7 h-7 text-ink-muted mx-auto" aria-hidden="true" />
            <div className="space-y-1">
              <p className="text-sm font-semibold text-ink">No documents uploaded yet</p>
              <p className="text-xs text-ink-muted max-w-sm mx-auto">
                Upload a PDF, PNG, or JPEG file to run OCR and structured extraction.
              </p>
            </div>
            <Link to="/upload">
              <Button size="sm" variant="primary">Upload Document</Button>
            </Link>
          </div>
        ) : (
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-edge bg-subtle text-ink-muted font-semibold uppercase tracking-wider text-[11px]">
                <th className="py-2.5 px-3">Document</th>
                <th className="py-2.5 px-3">Category &amp; Confidence</th>
                <th className="py-2.5 px-3">Processing / Workflow</th>
                <th className="py-2.5 px-3 text-right">Size</th>
                <th className="py-2.5 px-3">Uploaded</th>
                <th className="py-2.5 px-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-edge">
              {documents.slice(0, 5).map((doc) => {
                const name = doc.effective_name || doc.display_name || doc.filename;
                const catMeta = getCategoryMeta(doc.document_type);
                const confPct =
                  doc.classification_confidence !== null && doc.classification_confidence !== undefined
                    ? Math.round(doc.classification_confidence * 100)
                    : null;

                return (
                  <tr key={doc.id} className="hover:bg-subtle transition-colors duration-150">
                    <td className="py-2.5 px-3 max-w-[220px]">
                      <div className="flex items-center gap-2 min-w-0">
                        <FileText className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
                        <Link
                          to={`/documents/${doc.id}`}
                          className="font-medium text-ink hover:text-accent truncate"
                          title={name}
                        >
                          {name}
                        </Link>
                      </div>
                    </td>
                    <td className="py-2.5 px-3 whitespace-nowrap">
                      <div className="flex items-center gap-1.5">
                        <span className="text-ink-secondary font-medium">{catMeta.label}</span>
                        {confPct !== null && (
                          <span
                            className={`font-mono tabular-nums font-semibold ${
                              confPct < 70
                                ? 'text-status-warning'
                                : confPct < 85
                                  ? 'text-status-info'
                                  : 'text-status-success'
                            }`}
                          >
                            {confPct}%
                          </span>
                        )}
                        {doc.classification_needs_review && (
                          <AlertTriangle
                            className="w-3.5 h-3.5 text-status-warning shrink-0"
                            title="Classification requires review"
                            aria-label="Classification requires review"
                          />
                        )}
                      </div>
                    </td>
                    <td className="py-2.5 px-3 whitespace-nowrap">
                      <div className="flex items-center gap-1.5">
                        {getStatusBadge(doc.status)}
                        {doc.workflow_status && (
                          <WorkflowStatusBadge status={doc.workflow_status} size="xs" showIcon={false} />
                        )}
                      </div>
                    </td>
                    <td className="py-2.5 px-3 text-right text-ink-muted font-mono tabular-nums whitespace-nowrap">
                      {formatFileSize(doc.file_size)}
                    </td>
                    <td className="py-2.5 px-3 text-ink-muted font-mono tabular-nums whitespace-nowrap">
                      {formatDate(doc.created_at)}
                    </td>
                    <td className="py-2.5 px-3 text-right whitespace-nowrap">
                      <Link to={`/documents/${doc.id}`}>
                        <Button size="xs" variant="outline">
                          Inspect
                        </Button>
                      </Link>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </Card>
  );
}
