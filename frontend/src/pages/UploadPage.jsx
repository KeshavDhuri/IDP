import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { UploadCloud, FileText, CheckCircle2, ShieldCheck, Zap, Layers, ArrowRight } from 'lucide-react';
import { UploadDropzone } from '../components/documents/UploadDropzone';
import { Card, CardHeader, CardTitle, CardDescription } from '../components/ui/Card';
import { Button } from '../components/ui/Button';

export function UploadPage() {
  const [lastUploadedDoc, setLastUploadedDoc] = useState(null);
  const navigate = useNavigate();

  const handleUploadSuccess = (doc) => {
    setLastUploadedDoc(doc);
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      {/* Header */}
      <div className="space-y-1">
        <h2 className="text-lg sm:text-xl font-bold text-white tracking-tight">
          Upload Documents
        </h2>
        <p className="text-xs text-slate-400">
          Upload resumes, invoices, or receipts for high-precision text extraction and field identification.
        </p>
      </div>

      {/* Main Upload Dropzone */}
      <UploadDropzone onUploadSuccess={handleUploadSuccess} />

      {/* Quick Action Card when Upload Completed */}
      {lastUploadedDoc && (
        <Card className="bg-brand-500/5 border-brand-500/30 p-5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-brand-500/10 border border-brand-500/30 text-brand-400">
              <FileText className="w-5 h-5" />
            </div>
            <div>
              <h4 className="text-sm font-semibold text-white">
                {lastUploadedDoc.filename} is ready
              </h4>
              <p className="text-xs text-slate-400">
                Document #{lastUploadedDoc.id} • Next: Run Text Extraction & OCR
              </p>
            </div>
          </div>
          <Button
            size="sm"
            variant="primary"
            onClick={() => navigate(`/documents/${lastUploadedDoc.id}`)}
            rightIcon={<ArrowRight className="w-4 h-4" />}
          >
            Open Document Workspace
          </Button>
        </Card>
      )}

      {/* Extraction Pipeline Rules & Specs */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2">
        <Card className="space-y-2 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-brand-300">
            <Zap className="w-4 h-4 text-brand-400" /> Fast Text Extraction
          </div>
          <p className="text-xs text-slate-400">
            Native PyMuPDF text stream extraction with 10-30ms round-trip processing time.
          </p>
        </Card>

        <Card className="space-y-2 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-emerald-300">
            <ShieldCheck className="w-4 h-4 text-emerald-400" /> Verified Storage
          </div>
          <p className="text-xs text-slate-400">
            SHA magic byte verification prevents executable spoofing and enforces 25 MB limits.
          </p>
        </Card>

        <Card className="space-y-2 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-purple-300">
            <Layers className="w-4 h-4 text-purple-400" /> Structured Fields
          </div>
          <p className="text-xs text-slate-400">
            Deterministic regex and section-bounded entity extraction into MySQL tables.
          </p>
        </Card>
      </div>
    </div>
  );
}
