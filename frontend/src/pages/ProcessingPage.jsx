import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Cpu, RefreshCw, Layers, CheckCircle2, Clock, AlertCircle, ArrowRight, FileText } from 'lucide-react';
import { documentsApi } from '../services/api';
import { Card, CardHeader, CardTitle, CardDescription } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { useToast } from '../context/ToastContext';

export function ProcessingPage() {
  const [documents, setDocuments] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [processingId, setProcessingId] = useState(null);

  const toast = useToast();

  const fetchDocuments = async () => {
    try {
      setIsLoading(true);
      const data = await documentsApi.list({ skip: 0, limit: 100 });
      setDocuments(data.documents || []);
    } catch (err) {
      toast.error('Failed to load processing queue.');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchDocuments();
  }, []);

  const handleProcess = async (docId) => {
    setProcessingId(docId);
    try {
      const res = await documentsApi.process(docId);
      toast.success(`Processed "${res.extraction_method}" in ${res.processing_time_ms}ms.`);
      fetchDocuments();
    } catch (err) {
      const msg = err.response?.data?.message || err.message || 'Processing failed.';
      toast.error(msg);
    } finally {
      setProcessingId(null);
    }
  };

  const pendingDocs = documents.filter((d) => d.status === 'uploaded');
  const completedDocs = documents.filter((d) => d.status === 'completed');
  const failedDocs = documents.filter((d) => d.status === 'failed');

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-white tracking-tight">Processing & Review Queue</h2>
          <p className="text-xs text-slate-400">
            Monitor OCR pipelines, raw text extraction execution, and pending document workloads.
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={fetchDocuments} isLoading={isLoading} leftIcon={<RefreshCw className="w-3.5 h-3.5" />}>
          Refresh Queue
        </Button>
      </div>

      {/* Queue KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Card className="p-4 border-amber-500/30 bg-amber-500/5">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-amber-300">Pending Ingestion</p>
              <p className="text-2xl font-bold font-mono text-white mt-1">{pendingDocs.length}</p>
            </div>
            <Clock className="w-6 h-6 text-amber-400 opacity-80" />
          </div>
        </Card>

        <Card className="p-4 border-emerald-500/30 bg-emerald-500/5">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-emerald-300">OCR Processed</p>
              <p className="text-2xl font-bold font-mono text-white mt-1">{completedDocs.length}</p>
            </div>
            <CheckCircle2 className="w-6 h-6 text-emerald-400 opacity-80" />
          </div>
        </Card>

        <Card className="p-4 border-rose-500/30 bg-rose-500/5">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-rose-300">Processing Failures</p>
              <p className="text-2xl font-bold font-mono text-white mt-1">{failedDocs.length}</p>
            </div>
            <AlertCircle className="w-6 h-6 text-rose-400 opacity-80" />
          </div>
        </Card>
      </div>

      {/* Pending Queue Section */}
      <Card className="p-0 overflow-hidden">
        <div className="p-4 border-b border-slate-800 bg-surface-900 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-amber-400" />
            <h3 className="text-sm font-semibold text-white">Pending Document Processing</h3>
            <Badge variant="warning" size="xs">{pendingDocs.length} Pending</Badge>
          </div>
        </div>

        <div className="divide-y divide-slate-800/60">
          {pendingDocs.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-400 space-y-1">
              <CheckCircle2 className="w-6 h-6 text-emerald-400 mx-auto" />
              <p className="font-semibold text-slate-300">All documents are processed</p>
              <p>No documents currently awaiting OCR or text extraction in the queue.</p>
            </div>
          ) : (
            pendingDocs.map((doc) => (
              <div
                key={doc.id}
                className="p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 hover:bg-surface-850/50 transition-colors"
              >
                <div className="flex items-center gap-3">
                  <div className="p-2 rounded-lg bg-surface-800 border border-slate-700 text-brand-400">
                    <FileText className="w-4 h-4" />
                  </div>
                  <div>
                    <h4 className="text-xs font-semibold text-white">{doc.filename}</h4>
                    <p className="text-[11px] text-slate-400 font-mono">
                      #{doc.id} • {doc.mime_type} • Uploaded {new Date(doc.created_at).toLocaleDateString()}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <Button
                    size="xs"
                    variant="primary"
                    isLoading={processingId === doc.id}
                    onClick={() => handleProcess(doc.id)}
                    leftIcon={<Cpu className="w-3 h-3" />}
                  >
                    Run OCR Pipeline
                  </Button>
                  <Link to={`/documents/${doc.id}`}>
                    <Button size="xs" variant="outline">
                      Details
                    </Button>
                  </Link>
                </div>
              </div>
            ))
          )}
        </div>
      </Card>
    </div>
  );
}
