import React, { useState, useMemo } from 'react';
import { Search, Filter, RefreshCw, FileText, UploadCloud } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Card } from '../ui/Card';
import { Input } from '../ui/Input';
import { Button } from '../ui/Button';
import { DocumentRow } from './DocumentRow';
import { DOCUMENT_CATEGORIES } from '../classification/DocumentTypeBadge';
import { WORKFLOW_STATUS_META, WORKFLOW_QUEUES } from '../workflows/WorkflowBadge';

export function DocumentTable({
  documents = [],
  isLoading = false,
  onRefresh,
  onProcess,
  onClassify,
  onRoute,
  onExtract,
  processingDocId,
  classifyingDocId,
  routingDocId,
  extractingDocId,
}) {
  const [searchTerm, setSearchTerm] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [typeFilter, setTypeFilter] = useState('all');
  const [workflowStatusFilter, setWorkflowStatusFilter] = useState('all');
  const [queueFilter, setQueueFilter] = useState('all');

  // Filter documents
  const filteredDocuments = useMemo(() => {
    return documents.filter((doc) => {
      const matchesSearch =
        doc.filename.toLowerCase().includes(searchTerm.toLowerCase()) ||
        String(doc.id).includes(searchTerm);
      const matchesStatus = statusFilter === 'all' || doc.status === statusFilter;
      const matchesType = typeFilter === 'all' || doc.document_type === typeFilter;
      const matchesWfStatus =
        workflowStatusFilter === 'all' || doc.workflow_status === workflowStatusFilter;
      const matchesQueue = queueFilter === 'all' || doc.assigned_queue === queueFilter;
      return matchesSearch && matchesStatus && matchesType && matchesWfStatus && matchesQueue;
    });
  }, [documents, searchTerm, statusFilter, typeFilter, workflowStatusFilter, queueFilter]);

  return (
    <Card className="p-0 overflow-hidden space-y-0">
      {/* Table Controls Bar */}
      <div className="p-4 border-b border-slate-800 bg-surface-900/90 flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        {/* Search */}
        <div className="max-w-xs w-full">
          <Input
            placeholder="Search by filename or ID..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            leftIcon={<Search className="w-4 h-4 text-slate-400" />}
          />
        </div>

        {/* Filters and Refresh */}
        <div className="flex flex-wrap items-center gap-2">
          {/* Status Filter */}
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter documents by status"
            className="bg-surface-950/80 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500"
          >
            <option value="all">All Statuses</option>
            <option value="completed">Completed</option>
            <option value="processing">Processing</option>
            <option value="uploaded">Uploaded (Pending)</option>
            <option value="failed">Failed</option>
          </select>

          {/* Type Filter */}
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            aria-label="Filter documents by document type"
            className="bg-surface-950/80 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500"
          >
            <option value="all">All Types</option>
            {DOCUMENT_CATEGORIES.map((cat) => (
              <option key={cat.value} value={cat.value}>
                {cat.label}
              </option>
            ))}
          </select>

          {/* Workflow Status Filter */}
          <select
            value={workflowStatusFilter}
            onChange={(e) => setWorkflowStatusFilter(e.target.value)}
            aria-label="Filter documents by workflow status"
            className="bg-surface-950/80 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500"
          >
            <option value="all">All Workflows</option>
            {Object.entries(WORKFLOW_STATUS_META).map(([key, meta]) => (
              <option key={key} value={key}>
                {meta.label}
              </option>
            ))}
          </select>

          {/* Queue Filter */}
          <select
            value={queueFilter}
            onChange={(e) => setQueueFilter(e.target.value)}
            aria-label="Filter documents by assigned queue"
            className="bg-surface-950/80 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500"
          >
            <option value="all">All Queues</option>
            {WORKFLOW_QUEUES.map((q) => (
              <option key={q} value={q}>
                {q}
              </option>
            ))}
          </select>

          {onRefresh && (
            <Button
              size="sm"
              variant="outline"
              onClick={onRefresh}
              isLoading={isLoading}
              title="Refresh table"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </Button>
          )}
        </div>
      </div>

      {/* Table Container */}
      <div className="overflow-x-auto">
        {isLoading ? (
          <div className="p-12 text-center text-slate-400 text-xs space-y-2">
            <RefreshCw className="w-6 h-6 animate-spin mx-auto text-brand-400" />
            <p>Loading document records...</p>
          </div>
        ) : filteredDocuments.length === 0 ? (
          <div className="p-12 text-center space-y-3">
            <div className="w-12 h-12 rounded-2xl bg-surface-800 border border-slate-700 flex items-center justify-center mx-auto text-slate-400">
              <FileText className="w-6 h-6" />
            </div>
            <div className="space-y-1">
              <h4 className="text-sm font-semibold text-white">No documents found</h4>
              <p className="text-xs text-slate-400 max-w-sm mx-auto">
                {searchTerm || statusFilter !== 'all' || typeFilter !== 'all'
                  ? 'No documents match the current filter criteria.'
                  : 'Get started by uploading your first document to the repository.'}
              </p>
            </div>
            {!searchTerm && statusFilter === 'all' && (
              <Link to="/upload">
                <Button size="sm" variant="primary" leftIcon={<UploadCloud className="w-4 h-4" />}>
                  Upload Document
                </Button>
              </Link>
            )}
          </div>
        ) : (
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-slate-800 bg-surface-950/60 text-slate-400 font-semibold uppercase tracking-wider text-[10px]">
                <th className="py-3 px-4">Document File</th>
                <th className="py-3 px-4">Classification</th>
                <th className="py-3 px-4">Size</th>
                <th className="py-3 px-4">Status & Workflow</th>
                <th className="py-3 px-4">Date Ingested</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredDocuments.map((doc) => (
                <DocumentRow
                  key={doc.id}
                  document={doc}
                  onProcess={onProcess}
                  onClassify={onClassify}
                  onRoute={onRoute}
                  onExtract={onExtract}
                  isProcessing={processingDocId === doc.id}
                  isClassifying={classifyingDocId === doc.id}
                  isRouting={routingDocId === doc.id}
                  isExtracting={extractingDocId === doc.id}
                />
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Table Footer */}
      <div className="p-3 border-t border-slate-800 bg-surface-950/40 flex items-center justify-between text-xs text-slate-400 px-4">
        <span>Showing {filteredDocuments.length} of {documents.length} documents</span>
        <span className="text-[11px] font-mono">IDP v1.0 Production Repo</span>
      </div>
    </Card>
  );
}
