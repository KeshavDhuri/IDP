import React from 'react';
import { Link } from 'react-router-dom';
import { FileText, ArrowRight, Clock, FileCheck, AlertCircle, ArrowUpRight, AlertTriangle } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardDescription } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { DocumentTypeBadge } from '../classification/DocumentTypeBadge';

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
      <div className="p-5 border-b border-slate-800 flex items-center justify-between">
        <div>
          <CardTitle>Recent Documents</CardTitle>
          <CardDescription>Latest files ingested into the processing pipeline</CardDescription>
        </div>
        <Link to="/documents">
          <Button variant="ghost" size="xs" rightIcon={<ArrowRight className="w-3.5 h-3.5" />}>
            View All
          </Button>
        </Link>
      </div>

      <div className="overflow-x-auto">
        {isLoading ? (
          <div className="p-8 text-center text-slate-400 text-xs">
            Loading recent documents...
          </div>
        ) : documents.length === 0 ? (
          <div className="p-10 text-center space-y-3">
            <div className="w-12 h-12 rounded-2xl bg-surface-800 border border-slate-700 flex items-center justify-center mx-auto text-slate-400">
              <FileText className="w-6 h-6" />
            </div>
            <div className="space-y-1">
              <p className="text-sm font-semibold text-white">No documents uploaded yet</p>
              <p className="text-xs text-slate-400 max-w-sm mx-auto">
                Upload your first resume, invoice, or receipt to test OCR and structured extraction.
              </p>
            </div>
            <Link to="/upload">
              <Button size="sm" variant="primary">Upload Document</Button>
            </Link>
          </div>
        ) : (
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-slate-800 bg-surface-950/40 text-slate-400 font-semibold">
                <th className="py-3 px-4">Document</th>
                <th className="py-3 px-4">Type</th>
                <th className="py-3 px-4">Size</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">Uploaded</th>
                <th className="py-3 px-4 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {documents.slice(0, 5).map((doc) => (
                <tr key={doc.id} className="hover:bg-surface-850/50 transition-colors">
                  <td className="py-3 px-4">
                    <div className="flex items-center gap-2.5">
                      <FileText className="w-4 h-4 text-brand-400 shrink-0" />
                      <span
                        className="font-medium text-slate-200 truncate max-w-[200px]"
                        title={doc.effective_name || doc.display_name || doc.filename}
                      >
                        {doc.effective_name || doc.display_name || doc.filename}
                      </span>
                    </div>
                  </td>
                  <td className="py-3 px-4">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <DocumentTypeBadge documentType={doc.document_type} size="xs" />
                      {doc.classification_confidence !== null && doc.classification_confidence !== undefined && (
                        <span className="text-[10px] font-mono text-slate-300">
                          {Math.round(doc.classification_confidence * 100)}%
                        </span>
                      )}
                      {doc.classification_needs_review && (
                        <AlertTriangle
                          className="w-3.5 h-3.5 text-amber-400"
                          title="Classification requires review"
                        />
                      )}
                    </div>
                  </td>
                  <td className="py-3 px-4 text-slate-400 font-mono">
                    {formatFileSize(doc.file_size)}
                  </td>
                  <td className="py-3 px-4">
                    {getStatusBadge(doc.status)}
                  </td>
                  <td className="py-3 px-4 text-slate-400 whitespace-nowrap">
                    {formatDate(doc.created_at)}
                  </td>
                  <td className="py-3 px-4 text-right">
                    <Link to={`/documents/${doc.id}`}>
                      <Button size="xs" variant="outline" rightIcon={<ArrowUpRight className="w-3 h-3" />}>
                        Inspect
                      </Button>
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Card>
  );
}
