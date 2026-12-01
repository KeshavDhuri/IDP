import React, { useState, useRef } from 'react';
import { UploadCloud, FileText, CheckCircle2, AlertCircle, Loader2, ArrowRight } from 'lucide-react';
import { documentsApi } from '../../services/api';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { useToast } from '../../context/ToastContext';
import { extractApiErrorMessage } from '../../utils/errorMessage';

export function UploadDropzone({ onUploadSuccess }) {
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadedDoc, setUploadedDoc] = useState(null);
  const [errorMessage, setErrorMessage] = useState(null);

  const fileInputRef = useRef(null);
  const toast = useToast();

  const handleDragOver = (e) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setIsDragging(false);
    const files = e.dataTransfer.files;
    if (files.length > 0) {
      processFile(files[0]);
    }
  };

  const handleFileSelect = (e) => {
    const files = e.target.files;
    if (files.length > 0) {
      processFile(files[0]);
    }
  };

  const processFile = async (file) => {
    setErrorMessage(null);
    setUploadedDoc(null);

    // Validate size (25MB)
    if (file.size > 25 * 1024 * 1024) {
      const msg = 'File exceeds maximum upload size of 25 MB.';
      setErrorMessage(msg);
      toast.error(msg);
      return;
    }

    // Validate type
    const validTypes = ['application/pdf', 'image/png', 'image/jpeg', 'image/jpg'];
    if (!validTypes.includes(file.type) && !file.name.match(/\.(pdf|png|jpe?g)$/i)) {
      const msg = 'Invalid format. Only PDF, PNG, and JPEG documents are supported.';
      setErrorMessage(msg);
      toast.error(msg);
      return;
    }

    setIsUploading(true);
    setUploadProgress(0);

    try {
      const result = await documentsApi.upload(file, (progressEvent) => {
        if (progressEvent.total) {
          const percent = Math.round((progressEvent.loaded * 100) / progressEvent.total);
          setUploadProgress(percent);
        }
      });

      setUploadedDoc(result);
      toast.success(`Successfully uploaded "${file.name}"`);
      if (onUploadSuccess) onUploadSuccess(result);
    } catch (err) {
      const detail = extractApiErrorMessage(err, 'Failed to upload document.');
      setErrorMessage(detail);
      toast.error(detail);
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Drop Area */}
      <div
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onClick={() => !isUploading && fileInputRef.current?.click()}
        className={`relative border-2 border-dashed rounded-2xl p-8 sm:p-12 text-center transition-all cursor-pointer ${
          isDragging
            ? 'border-brand-500 bg-brand-500/5 ring-4 ring-brand-500/10'
            : 'border-slate-800 hover:border-slate-700 bg-surface-900/60 hover:bg-surface-850/60'
        } ${isUploading ? 'pointer-events-none opacity-80' : ''}`}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
          onChange={handleFileSelect}
          className="hidden"
        />

        <div className="max-w-md mx-auto space-y-4">
          <div className="w-14 h-14 rounded-2xl bg-brand-500/10 border border-brand-500/30 text-brand-400 flex items-center justify-center mx-auto shadow-sm">
            {isUploading ? (
              <Loader2 className="w-7 h-7 animate-spin text-brand-400" />
            ) : (
              <UploadCloud className="w-7 h-7" />
            )}
          </div>

          <div className="space-y-1.5">
            <h3 className="text-sm sm:text-base font-semibold text-white">
              {isDragging ? 'Drop document here' : 'Drag & drop your document here, or click to browse'}
            </h3>
            <p className="text-xs text-slate-400">
              Supports native PDF text and high-resolution scanned receipts/invoices (PNG, JPEG).
            </p>
          </div>

          {/* Upload Progress Indicator */}
          {isUploading && (
            <div className="space-y-2 pt-2">
              <div className="w-full bg-slate-800 rounded-full h-2 overflow-hidden">
                <div
                  className="bg-brand-500 h-full transition-all duration-300 rounded-full"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
              <p className="text-xs text-brand-300 font-mono font-medium">
                Uploading... {uploadProgress}%
              </p>
            </div>
          )}

          {/* File format guidelines */}
          <div className="flex flex-wrap items-center justify-center gap-2 pt-2">
            <Badge variant="default" size="xs">PDF (Native & Scanned)</Badge>
            <Badge variant="default" size="xs">PNG</Badge>
            <Badge variant="default" size="xs">JPEG</Badge>
            <Badge variant="brand" size="xs">Up to 25 MB</Badge>
          </div>
        </div>
      </div>

      {/* Error Alert */}
      {errorMessage && (
        <div className="p-4 bg-rose-500/10 border border-rose-500/30 rounded-xl flex items-center gap-3 text-xs text-rose-300">
          <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      )}

      {/* Success Notification Card */}
      {uploadedDoc && (
        <div className="p-4 bg-emerald-500/10 border border-emerald-500/30 rounded-xl flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
            <div>
              <p className="text-xs font-semibold text-white">
                Upload successful: <span className="text-emerald-300">{uploadedDoc.filename}</span>
              </p>
              <p className="text-[11px] text-slate-400">
                Document ID: #{uploadedDoc.id} • Status: {uploadedDoc.status}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button
              size="xs"
              variant="outline"
              onClick={() => {
                setUploadedDoc(null);
                fileInputRef.current?.click();
              }}
            >
              Upload Another
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
