import React, { useState, useEffect } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import {
  FileText,
  Cpu,
  Layers,
  ArrowLeft,
  RefreshCw,
  Clock,
  Sparkles,
  ShieldCheck,
  Download,
  AlertCircle,
} from 'lucide-react';
import { documentsApi } from '../services/api';
import { Card, CardHeader, CardTitle, CardDescription } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Tabs } from '../components/ui/Tabs';
import { ProcessingPipeline } from '../components/processing/ProcessingPipeline';
import { RawTextViewer } from '../components/processing/RawTextViewer';
import { ExtractionPanel } from '../components/extraction/ExtractionPanel';
import { useToast } from '../context/ToastContext';

export function DocumentDetailsPage() {
  const { id } = useParams();
  const documentId = parseInt(id, 10);

  const [document, setDocument] = useState(null);
  const [extraction, setExtraction] = useState(null);
  const [fields, setFields] = useState([]);
  const [activeTab, setActiveTab] = useState('fields'); // 'fields' | 'raw_text' | 'pipeline'

  const [isLoading, setIsLoading] = useState(true);
  const [isProcessing, setIsProcessing] = useState(false);
  const [isExtracting, setIsExtracting] = useState(false);

  const toast = useToast();
  const navigate = useNavigate();

  const loadDocumentData = async () => {
    if (!documentId) return;
    setIsLoading(true);

    try {
      // 1. Load document metadata
      const docData = await documentsApi.get(documentId);
      setDocument(docData);

      // 2. If completed, load raw extraction
      if (docData.status === 'completed') {
        try {
          const extData = await documentsApi.getExtraction(documentId);
          setExtraction(extData);
        } catch (extErr) {
          console.log('No raw extraction found yet:', extErr);
          setExtraction(null);
        }

        // 3. Load structured fields
        try {
          const fieldsData = await documentsApi.getFields(documentId);
          setFields(fieldsData.fields || []);
        } catch (fieldErr) {
          console.log('No structured fields extracted yet:', fieldErr);
          setFields([]);
        }
      }
    } catch (err) {
      toast.error('Failed to load document details.');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadDocumentData();
  }, [documentId]);

  const handleProcess = async () => {
    setIsProcessing(true);
    try {
      const res = await documentsApi.process(documentId);
      toast.success(`Text extracted via ${res.extraction_method} in ${res.processing_time_ms}ms.`);
      await loadDocumentData();
    } catch (err) {
      const msg = err.response?.data?.message || err.message || 'Processing failed.';
      toast.error(msg);
    } finally {
      setIsProcessing(false);
    }
  };

  const handleExtract = async () => {
    setIsExtracting(true);
    try {
      const res = await documentsApi.extractFields(documentId);
      toast.success(`Extracted ${res.fields_extracted} structured fields in ${res.processing_time_ms}ms.`);
      await loadDocumentData();
      setActiveTab('fields');
    } catch (err) {
      const msg = err.response?.data?.message || err.message || 'Structured extraction failed.';
      toast.error(msg);
    } finally {
      setIsExtracting(false);
    }
  };

  if (isLoading && !document) {
    return (
      <div className="p-16 text-center text-slate-400 text-xs space-y-3">
        <RefreshCw className="w-8 h-8 animate-spin mx-auto text-brand-400" />
        <p>Loading document intelligence workspace #{documentId}...</p>
      </div>
    );
  }

  if (!document) {
    return (
      <div className="p-12 text-center space-y-4">
        <AlertCircle className="w-8 h-8 text-rose-400 mx-auto" />
        <h3 className="text-base font-semibold text-white">Document Not Found</h3>
        <p className="text-xs text-slate-400">The document #{documentId} does not exist or you do not have permission.</p>
        <Link to="/documents">
          <Button size="sm" variant="outline">Return to Repository</Button>
        </Link>
      </div>
    );
  }

  const tabs = [
    { id: 'fields', label: 'Structured Fields', icon: <Layers className="w-3.5 h-3.5" />, badge: fields.length },
    { id: 'raw_text', label: 'Raw Extracted Text', icon: <FileText className="w-3.5 h-3.5" /> },
    { id: 'pipeline', label: 'Processing Lifecycle', icon: <Cpu className="w-3.5 h-3.5" /> },
  ];

  return (
    <div className="space-y-6">
      {/* Top Header & Breadcrumbs */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 pb-2 border-b border-slate-800">
        <div className="flex items-center gap-3">
          <Link to="/documents">
            <Button size="xs" variant="ghost" className="p-2">
              <ArrowLeft className="w-4 h-4" />
            </Button>
          </Link>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base sm:text-lg font-bold text-white tracking-tight truncate max-w-sm sm:max-w-md">
                {document.filename}
              </h2>
              <Badge variant="brand" size="xs">#{document.id}</Badge>
              <Badge variant={document.status === 'completed' ? 'success' : 'warning'} size="xs" dot>
                {document.status}
              </Badge>
            </div>
            <p className="text-[11px] text-slate-400 font-mono mt-0.5">
              Type: {document.document_type.toUpperCase()} • Size: {(document.file_size / 1024).toFixed(1)} KB • Ingested: {new Date(document.created_at).toLocaleString()}
            </p>
          </div>
        </div>

        {/* Global Actions */}
        <div className="flex flex-wrap items-center gap-2">
          {document.status === 'uploaded' && (
            <Button
              size="sm"
              variant="primary"
              isLoading={isProcessing}
              onClick={handleProcess}
              leftIcon={<Cpu className="w-4 h-4" />}
            >
              Run OCR Pipeline
            </Button>
          )}

          {document.status === 'completed' && (
            <Button
              size="sm"
              variant="primary"
              isLoading={isExtracting}
              onClick={handleExtract}
              leftIcon={<Sparkles className="w-4 h-4" />}
            >
              Extract Fields
            </Button>
          )}

          <Button
            size="sm"
            variant="outline"
            onClick={loadDocumentData}
            title="Refresh state"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {/* Main Grid: Left metadata & Right Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column: Document Spec & Lifecycle */}
        <div className="space-y-6 lg:col-span-1">
          {/* Metadata Card */}
          <Card className="space-y-3 p-4">
            <CardHeader className="p-0 pb-2">
              <CardTitle className="text-xs uppercase tracking-wider text-slate-400">
                File Specifications
              </CardTitle>
            </CardHeader>
            <div className="space-y-2 text-xs divide-y divide-slate-800/60">
              <div className="flex justify-between py-1">
                <span className="text-slate-400">Stored Name:</span>
                <span className="font-mono text-slate-200 text-[11px] truncate max-w-[160px]" title={document.stored_filename}>
                  {document.stored_filename}
                </span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-slate-400">MIME Type:</span>
                <span className="font-mono text-slate-200 text-[11px]">{document.mime_type}</span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-slate-400">Extraction Method:</span>
                <span className="font-mono text-brand-300 text-[11px]">
                  {extraction?.extraction_method || 'None'}
                </span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-slate-400">Processing Time:</span>
                <span className="font-mono text-slate-200 text-[11px]">
                  {extraction?.processing_time_ms ? `${extraction.processing_time_ms} ms` : 'N/A'}
                </span>
              </div>
            </div>
          </Card>

          {/* Pipeline Stepper */}
          <ProcessingPipeline
            document={document}
            extraction={extraction}
            fields={fields}
            isProcessing={isProcessing}
            isExtracting={isExtracting}
          />
        </div>

        {/* Right Column: Tabbed Intelligence Workspace */}
        <div className="lg:col-span-2 space-y-4">
          <Tabs tabs={tabs} activeTab={activeTab} onChange={setActiveTab} />

          {activeTab === 'fields' && (
            <ExtractionPanel
              fields={fields}
              documentId={document.id}
              onExtract={handleExtract}
              isExtracting={isExtracting}
            />
          )}

          {activeTab === 'raw_text' && (
            <RawTextViewer
              rawText={extraction?.raw_text || ''}
              extractionMethod={extraction?.extraction_method}
              processingTimeMs={extraction?.processing_time_ms}
            />
          )}

          {activeTab === 'pipeline' && (
            <div className="space-y-4">
              <ProcessingPipeline
                document={document}
                extraction={extraction}
                fields={fields}
                isProcessing={isProcessing}
                isExtracting={isExtracting}
              />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
