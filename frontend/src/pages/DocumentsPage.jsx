import React, { useState, useEffect, useRef, useCallback } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { documentsApi, workflowsApi, jobsApi } from '../services/api';
import { DocumentTable } from '../components/documents/DocumentTable';
import { ExportDialog } from '../components/exports/ExportDialog';
import { Modal } from '../components/ui/Modal';
import { Input } from '../components/ui/Input';
import { Button } from '../components/ui/Button';
import { useToast } from '../context/ToastContext';

const DEFAULT_FILTERS = {
  search_scope: 'all',
  archived: 'active',
  document_type: '',
  status: '',
  workflow_status: '',
  assigned_queue: '',
  job_status: '',
  file_format: '',
  extraction_method: '',
  review_filter: '',
  confidence_min: '',
  confidence_max: '',
  date_from: '',
  date_to: '',
};

export function DocumentsPage() {
  const [searchParams, setSearchParams] = useSearchParams();

  // Initialize filter/search/pagination state from URL query params
  const [searchInput, setSearchInput] = useState(() => searchParams.get('search') || '');
  const [debouncedSearch, setDebouncedSearch] = useState(() => searchParams.get('search') || '');
  const [filters, setFilters] = useState(() => ({
    search_scope: searchParams.get('scope') || 'all',
    archived: searchParams.get('archived') || 'active',
    document_type: searchParams.get('document_type') || '',
    status: searchParams.get('status') || '',
    workflow_status: searchParams.get('workflow_status') || '',
    assigned_queue: searchParams.get('assigned_queue') || '',
    job_status: searchParams.get('job_status') || '',
    file_format: searchParams.get('file_format') || '',
    extraction_method: searchParams.get('extraction_method') || '',
    review_filter: searchParams.get('review_filter') || '',
    confidence_min: searchParams.get('confidence_min') || '',
    confidence_max: searchParams.get('confidence_max') || '',
    date_from: searchParams.get('date_from') || '',
    date_to: searchParams.get('date_to') || '',
  }));
  const [sortBy, setSortBy] = useState(() => searchParams.get('sort_by') || 'created_at');
  const [sortOrder, setSortOrder] = useState(() => searchParams.get('sort_order') || 'desc');
  const [page, setPage] = useState(() => Math.max(1, parseInt(searchParams.get('page') || '1', 10) || 1));
  const [limit, setLimit] = useState(() => {
    const parsed = parseInt(searchParams.get('limit') || '25', 10);
    return [10, 25, 50, 100].includes(parsed) ? parsed : 25;
  });

  const [documents, setDocuments] = useState([]);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [selectedIds, setSelectedIds] = useState([]);
  const [isBulkLoading, setIsBulkLoading] = useState(false);
  const [bulkSummary, setBulkSummary] = useState(null);

  const [processingDocId, setProcessingDocId] = useState(null);
  const [classifyingDocId, setClassifyingDocId] = useState(null);
  const [routingDocId, setRoutingDocId] = useState(null);
  const [extractingDocId, setExtractingDocId] = useState(null);
  const [mutatingDocId, setMutatingDocId] = useState(null);

  // Rename & Delete Modals
  const [renameTarget, setRenameTarget] = useState(null);
  const [renameValue, setRenameValue] = useState('');
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [bulkDeleteConfirmOpen, setBulkDeleteConfirmOpen] = useState(false);
  const [exportDialogScope, setExportDialogScope] = useState(null);

  const toast = useToast();
  const navigate = useNavigate();
  const requestSeqRef = useRef(0);
  const abortCtrlRef = useRef(null);

  // Debounce search input (300ms) and switch to relevance sort automatically on new query
  useEffect(() => {
    const timer = setTimeout(() => {
      const trimmed = searchInput.trim();
      setDebouncedSearch(trimmed);
      setPage(1);
      if (trimmed && sortBy === 'created_at') {
        setSortBy('relevance');
        setSortOrder('desc');
      } else if (!trimmed && sortBy === 'relevance') {
        setSortBy('created_at');
        setSortOrder('desc');
      }
    }, 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  // Synchronize clean URL params for shareability & reload resilience
  useEffect(() => {
    const nextParams = new URLSearchParams();
    if (debouncedSearch) nextParams.set('search', debouncedSearch);
    if (filters.search_scope && filters.search_scope !== 'all') nextParams.set('scope', filters.search_scope);
    if (filters.archived && filters.archived !== 'active') nextParams.set('archived', filters.archived);
    Object.entries(filters).forEach(([k, v]) => {
      if (k !== 'search_scope' && k !== 'archived' && v !== '' && v !== undefined && v !== null) {
        nextParams.set(k, String(v));
      }
    });
    if (sortBy && sortBy !== 'created_at') nextParams.set('sort_by', sortBy);
    if (sortOrder && sortOrder !== 'desc') nextParams.set('sort_order', sortOrder);
    if (page > 1) nextParams.set('page', String(page));
    if (limit !== 25) nextParams.set('limit', String(limit));
    setSearchParams(nextParams, { replace: true });
  }, [debouncedSearch, filters, sortBy, sortOrder, page, limit]);

  const buildApiParams = useCallback(() => {
    const params = {
      skip: (page - 1) * limit,
      limit,
      archived: filters.archived || 'active',
      sort_by: sortBy,
      sort_order: sortOrder,
    };
    if (debouncedSearch) {
      params.search = debouncedSearch;
      params.search_scope = filters.search_scope || 'all';
    }
    if (filters.document_type) params.document_type = filters.document_type;
    if (filters.status) params.status = filters.status;
    if (filters.workflow_status) params.workflow_status = filters.workflow_status;
    if (filters.assigned_queue) params.assigned_queue = filters.assigned_queue;
    if (filters.job_status) params.job_status = filters.job_status;
    if (filters.file_format) params.file_format = filters.file_format;
    if (filters.extraction_method) params.extraction_method = filters.extraction_method;
    if (filters.confidence_min !== '') params.confidence_min = filters.confidence_min;
    if (filters.confidence_max !== '') params.confidence_max = filters.confidence_max;
    if (filters.date_from) params.date_from = filters.date_from;
    if (filters.date_to) params.date_to = filters.date_to;

    switch (filters.review_filter) {
      case 'classification_review':
        params.needs_review = true;
        break;
      case 'classification_verified':
        params.classification_reviewed = true;
        break;
      case 'unclassified':
        params.unclassified = true;
        break;
      case 'fields_review':
        params.has_fields_needing_review = true;
        break;
      case 'edited_fields':
        params.has_edited_fields = true;
        break;
      case 'approved_fields':
        params.has_approved_fields = true;
        break;
      case 'reprocess_review':
        params.review_required_after_reprocess = true;
        break;
      default:
        break;
    }
    return params;
  }, [debouncedSearch, filters, sortBy, sortOrder, page, limit]);

  const fetchDocuments = useCallback(async () => {
    if (abortCtrlRef.current) {
      abortCtrlRef.current.abort();
    }
    const controller = new AbortController();
    abortCtrlRef.current = controller;
    const seq = ++requestSeqRef.current;

    try {
      setIsLoading(true);
      const data = await documentsApi.list(buildApiParams(), { signal: controller.signal });
      if (seq !== requestSeqRef.current) return;
      setDocuments(data.documents || []);
      setTotal(data.total ?? 0);
    } catch (err) {
      if (err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED') return;
      if (seq !== requestSeqRef.current) return;
      const msg = err.response?.data?.error?.message || err.response?.data?.message || 'Failed to load documents.';
      toast.error(msg);
    } finally {
      if (seq === requestSeqRef.current) {
        setIsLoading(false);
      }
    }
  }, [buildApiParams]);

  useEffect(() => {
    fetchDocuments();
    return () => {
      if (abortCtrlRef.current) abortCtrlRef.current.abort();
    };
  }, [fetchDocuments]);

  const handleFilterChange = (key, value) => {
    setFilters((prev) => ({ ...prev, [key]: value }));
    setPage(1);
    if (key === 'archived') {
      setSelectedIds([]);
      setBulkSummary(null);
    }
  };

  const handleResetFilters = () => {
    setSearchInput('');
    setDebouncedSearch('');
    setFilters({ ...DEFAULT_FILTERS });
    setSortBy('created_at');
    setSortOrder('desc');
    setPage(1);
    setSelectedIds([]);
    setBulkSummary(null);
  };

  const handleClearSearch = () => {
    setSearchInput('');
    setDebouncedSearch('');
    if (sortBy === 'relevance') setSortBy('created_at');
    setPage(1);
  };

  const handleSortChange = (field) => {
    if (sortBy === field) {
      setSortOrder((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(field);
      setSortOrder(field === 'filename' ? 'asc' : 'desc');
    }
    setPage(1);
  };

  const handleToggleSelect = (docId) => {
    setSelectedIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const handleToggleSelectPage = (pageIds) => {
    const allSelected = pageIds.length > 0 && pageIds.every((id) => selectedIds.includes(id));
    if (allSelected) {
      const pageSet = new Set(pageIds);
      setSelectedIds((prev) => prev.filter((id) => !pageSet.has(id)));
    } else {
      setSelectedIds((prev) => Array.from(new Set([...prev, ...pageIds])));
    }
  };

  const handleProcess = async (docId) => {
    setProcessingDocId(docId);
    try {
      const job = await jobsApi.submitForDocument(docId, {});
      toast.success(`Background job #${job.id} queued (${job.requested_extraction_mode}).`);
      fetchDocuments();
    } catch (err) {
      const msg = err.response?.data?.error?.message || err.response?.data?.message || err.message || 'Processing failed.';
      toast.error(msg);
    } finally {
      setProcessingDocId(null);
    }
  };

  const handleClassify = async (docId) => {
    setClassifyingDocId(docId);
    try {
      const clsRes = await documentsApi.classify(docId, false);
      if (clsRes.needs_review) {
        toast.warning(
          `Classified as ${clsRes.document_type.replace(/_/g, ' ')} (${Math.round(clsRes.confidence_score * 100)}%) — review needed.`
        );
      } else {
        toast.success(
          `Classified as ${clsRes.document_type.replace(/_/g, ' ')} (${Math.round(clsRes.confidence_score * 100)}%).`
        );
      }
      fetchDocuments();
    } catch (err) {
      const msg = err.response?.data?.error?.message || err.response?.data?.message || err.message || 'Classification failed.';
      toast.error(msg);
    } finally {
      setClassifyingDocId(null);
    }
  };

  const handleRoute = async (docId) => {
    setRoutingDocId(docId);
    try {
      const wfRes = await workflowsApi.execute(docId, false);
      toast.success(`Routed to "${wfRes.assigned_queue}" (${wfRes.workflow_status}).`);
      fetchDocuments();
    } catch (err) {
      const msg = err.response?.data?.error?.message || err.response?.data?.message || err.message || 'Workflow routing failed.';
      toast.error(msg);
    } finally {
      setRoutingDocId(null);
    }
  };

  const handleExtract = async (docId) => {
    setExtractingDocId(docId);
    try {
      const res = await documentsApi.extractFields(docId);
      toast.success(`Structured extraction completed: ${res.fields_extracted} fields found.`);
      navigate(`/documents/${docId}`);
    } catch (err) {
      const msg = err.response?.data?.error?.message || err.response?.data?.message || err.message || 'Extraction failed.';
      toast.error(msg);
    } finally {
      setExtractingDocId(null);
    }
  };

  const handleOpenRename = (doc) => {
    setRenameTarget(doc);
    setRenameValue(doc.effective_name || doc.display_name || doc.filename || '');
  };

  const handleConfirmRename = async (e) => {
    e.preventDefault();
    if (!renameTarget || !renameValue.trim()) return;
    setMutatingDocId(renameTarget.id);
    try {
      await documentsApi.rename(renameTarget.id, renameValue.trim());
      toast.success('Document renamed.');
      setRenameTarget(null);
      fetchDocuments();
    } catch (err) {
      const msg = err.response?.data?.error?.message || err.message || 'Rename failed.';
      toast.error(msg);
    } finally {
      setMutatingDocId(null);
    }
  };

  const handleArchive = async (doc) => {
    setMutatingDocId(doc.id);
    try {
      await documentsApi.archive(doc.id);
      toast.info(`Archived "${doc.effective_name || doc.filename}".`);
      setSelectedIds((prev) => prev.filter((id) => id !== doc.id));
      fetchDocuments();
    } catch (err) {
      const msg = err.response?.data?.error?.message || err.message || 'Archive failed.';
      toast.error(msg);
    } finally {
      setMutatingDocId(null);
    }
  };

  const handleRestore = async (doc) => {
    setMutatingDocId(doc.id);
    try {
      await documentsApi.restore(doc.id);
      toast.success(`Restored "${doc.effective_name || doc.filename}".`);
      setSelectedIds((prev) => prev.filter((id) => id !== doc.id));
      fetchDocuments();
    } catch (err) {
      const msg = err.response?.data?.error?.message || err.message || 'Restore failed.';
      toast.error(msg);
    } finally {
      setMutatingDocId(null);
    }
  };

  const handleConfirmDeleteSingle = async () => {
    if (!deleteTarget) return;
    const idToDelete = deleteTarget.id;
    setMutatingDocId(idToDelete);
    try {
      const res = await documentsApi.remove(idToDelete);
      toast.success(res.message || 'Document permanently deleted.');
      setDeleteTarget(null);
      setSelectedIds((prev) => prev.filter((id) => id !== idToDelete));
      fetchDocuments();
    } catch (err) {
      const msg = err.response?.data?.error?.message || err.message || 'Delete failed.';
      toast.error(msg);
    } finally {
      setMutatingDocId(null);
    }
  };

  const executeBulkRequest = async (action, extraPayload = {}) => {
    if (selectedIds.length === 0) return;
    setIsBulkLoading(true);
    try {
      const res = await documentsApi.bulkAction({
        action,
        document_ids: selectedIds,
        ...extraPayload,
      });
      setBulkSummary(res);
      if (res.failed_count === 0) {
        toast.success(`Bulk ${action}: ${res.succeeded_count} document(s) succeeded.`);
      } else {
        toast.warning(
          `Bulk ${action}: ${res.succeeded_count} succeeded, ${res.failed_count} failed.`
        );
      }
      if (action === 'archive' || action === 'restore' || action === 'delete') {
        const succeededSet = new Set(
          (res.results || []).filter((r) => r.status === 'succeeded').map((r) => r.document_id)
        );
        setSelectedIds((prev) => prev.filter((id) => !succeededSet.has(id)));
      }
      setBulkDeleteConfirmOpen(false);
      fetchDocuments();
    } catch (err) {
      const msg = err.response?.data?.error?.message || err.message || 'Bulk operation failed.';
      toast.error(msg);
    } finally {
      setIsBulkLoading(false);
    }
  };

  const handleBulkAction = (action) => {
    if (action === 'delete') {
      setBulkDeleteConfirmOpen(true);
      return;
    }
    executeBulkRequest(action);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-white tracking-tight">Document Repository</h2>
          <p className="text-xs text-slate-400">
            Search metadata, OCR text, and extracted fields, manage archives, and run bulk pipeline actions.
          </p>
        </div>
      </div>

      <DocumentTable
        documents={documents}
        total={total}
        isLoading={isLoading}
        searchInput={searchInput}
        onSearchInputChange={setSearchInput}
        onClearSearch={handleClearSearch}
        filters={filters}
        onFilterChange={handleFilterChange}
        onResetFilters={handleResetFilters}
        sortBy={sortBy}
        sortOrder={sortOrder}
        onSortChange={handleSortChange}
        page={page}
        limit={limit}
        onPageChange={setPage}
        onLimitChange={(nextLim) => {
          setLimit(nextLim);
          setPage(1);
        }}
        selectedIds={selectedIds}
        onToggleSelect={handleToggleSelect}
        onToggleSelectPage={handleToggleSelectPage}
        onClearSelection={() => setSelectedIds([])}
        onBulkAction={handleBulkAction}
        onOpenExport={(sc) => setExportDialogScope(sc)}
        isBulkLoading={isBulkLoading}
        bulkSummary={bulkSummary}
        onDismissBulkSummary={() => setBulkSummary(null)}
        onRefresh={fetchDocuments}
        onProcess={handleProcess}
        onClassify={handleClassify}
        onRoute={handleRoute}
        onExtract={handleExtract}
        onRename={handleOpenRename}
        onArchive={handleArchive}
        onRestore={handleRestore}
        onDelete={setDeleteTarget}
        processingDocId={processingDocId}
        classifyingDocId={classifyingDocId}
        routingDocId={routingDocId}
        extractingDocId={extractingDocId}
        mutatingDocId={mutatingDocId}
      />

      {/* Rename Modal */}
      <Modal
        isOpen={Boolean(renameTarget)}
        onClose={() => setRenameTarget(null)}
        title="Rename Document Display Name"
        description={renameTarget ? `Original filename: ${renameTarget.filename}` : ''}
        maxWidth="max-w-md"
      >
        <form onSubmit={handleConfirmRename} className="space-y-4">
          <Input
            label="Display Name"
            value={renameValue}
            onChange={(e) => setRenameValue(e.target.value)}
            maxLength={255}
            required
          />
          <div className="flex justify-end gap-2">
            <Button type="button" size="sm" variant="ghost" onClick={() => setRenameTarget(null)}>
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              variant="primary"
              isLoading={mutatingDocId === renameTarget?.id}
            >
              Save Name
            </Button>
          </div>
        </form>
      </Modal>

      {/* Single Permanent Delete Confirmation Modal */}
      <Modal
        isOpen={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        title="Permanently Delete Document"
        description="This action permanently deletes the document, extracted fields, workflows, job history, and stored file."
        maxWidth="max-w-md"
      >
        <div className="space-y-4 text-xs text-slate-300">
          <p>
            Are you sure you want to permanently delete{' '}
            <strong className="text-white">
              {deleteTarget?.effective_name || deleteTarget?.display_name || deleteTarget?.filename}
            </strong>{' '}
            (#{deleteTarget?.id})? This cannot be undone.
          </p>
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="ghost" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button
              size="sm"
              variant="outline"
              isLoading={mutatingDocId === deleteTarget?.id}
              onClick={handleConfirmDeleteSingle}
              className="border-rose-500/50 text-rose-300 hover:bg-rose-500/15"
            >
              Confirm Permanent Delete
            </Button>
          </div>
        </div>
      </Modal>

      {/* Bulk Permanent Delete Confirmation Modal */}
      <Modal
        isOpen={bulkDeleteConfirmOpen}
        onClose={() => setBulkDeleteConfirmOpen(false)}
        title={`Permanently Delete ${selectedIds.length} Document(s)`}
        description="This permanently removes selected documents, extracted data, workflows, and stored files."
        maxWidth="max-w-md"
      >
        <div className="space-y-4 text-xs text-slate-300">
          <p>
            You have selected <strong className="text-white">{selectedIds.length} document(s)</strong>{' '}
            for permanent deletion. Documents with active background jobs will be skipped safely.
          </p>
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="ghost" onClick={() => setBulkDeleteConfirmOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              variant="outline"
              isLoading={isBulkLoading}
              onClick={() => executeBulkRequest('delete', { confirm_delete: true })}
              className="border-rose-500/50 text-rose-300 hover:bg-rose-500/15"
            >
              Delete {selectedIds.length} Selected
            </Button>
          </div>
        </div>
      </Modal>

      {/* Structured Data Export Dialog */}
      <ExportDialog
        isOpen={Boolean(exportDialogScope)}
        onClose={() => setExportDialogScope(null)}
        initialScope={exportDialogScope || 'filtered'}
        selectedIds={selectedIds}
        activeFilters={(() => {
          const p = buildApiParams();
          delete p.skip;
          delete p.limit;
          delete p.archived;
          return p;
        })()}
        matchingCount={total}
        defaultCategory={filters.document_type || ''}
        hasUnreviewedWarning={documents.some(
          (d) => d.classification_needs_review || (d.fields_needing_review_count || 0) > 0
        )}
      />
    </div>
  );
}
