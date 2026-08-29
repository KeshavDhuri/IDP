import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { documentsApi } from '../services/api';
import { DocumentTable } from '../components/documents/DocumentTable';
import { useToast } from '../context/ToastContext';

export function DocumentsPage() {
  const [documents, setDocuments] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [processingDocId, setProcessingDocId] = useState(null);
  const [extractingDocId, setExtractingDocId] = useState(null);

  const toast = useToast();
  const navigate = useNavigate();

  const fetchDocuments = async () => {
    try {
      setIsLoading(true);
      const data = await documentsApi.list({ skip: 0, limit: 100 });
      setDocuments(data.documents || []);
    } catch (err) {
      toast.error('Failed to load documents.');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchDocuments();
  }, []);

  const handleProcess = async (docId) => {
    setProcessingDocId(docId);
    try {
      const res = await documentsApi.process(docId);
      toast.success(`Text extracted successfully (${res.extraction_method}, ${res.processing_time_ms}ms)`);
      fetchDocuments();
    } catch (err) {
      const msg = err.response?.data?.message || err.message || 'Processing failed.';
      toast.error(msg);
    } finally {
      setProcessingDocId(null);
    }
  };

  const handleExtract = async (docId) => {
    setExtractingDocId(docId);
    try {
      const res = await documentsApi.extractFields(docId);
      toast.success(`Structured extraction completed: ${res.fields_extracted} fields found.`);
      navigate(`/documents/${docId}`);
    } catch (err) {
      const msg = err.response?.data?.message || err.message || 'Extraction failed.';
      toast.error(msg);
    } finally {
      setExtractingDocId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-white tracking-tight">Document Repository</h2>
          <p className="text-xs text-slate-400">
            Browse, search, and manage ingested files with OCR and field extraction triggers.
          </p>
        </div>
      </div>

      <DocumentTable
        documents={documents}
        isLoading={isLoading}
        onRefresh={fetchDocuments}
        onProcess={handleProcess}
        onExtract={handleExtract}
        processingDocId={processingDocId}
        extractingDocId={extractingDocId}
      />
    </div>
  );
}
