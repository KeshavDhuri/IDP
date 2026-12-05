import React, { useState, useRef } from 'react';
import { UploadCloud, CheckCircle2, AlertCircle, Loader2 } from 'lucide-react';
import { documentsApi } from '../../services/api';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { useToast } from '../../context/ToastContext';
import { extractApiErrorMessage } from '../../utils/errorMessage';

export function UploadDropzone({ onUploadSuccess, compact = false }) {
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

    if (file.size > 25 * 1024 * 1024) {
      const msg = 'File exceeds maximum upload size of 25 MB.';
      setErrorMessage(msg);
      toast.error(msg);
      return;
    }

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

  const handleKeyDown = (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && !isUploading) {
      e.preventDefault();
      fileInputRef.current?.click();
    }
  };

  return (
    <div className="space-y-3">
      {/* Drop Area */}
      <div
        role="button"
        tabIndex={0}
        aria-label="Upload document dropzone. Press Enter or click to select a PDF, PNG, or JPEG file."
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onKeyDown={handleKeyDown}
        onClick={() => !isUploading && fileInputRef.current?.click()}
        className={`relative border-2 border-dashed rounded-lg text-center transition-colors duration-150 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary ${
          compact ? 'p-5' : 'p-8 sm:p-10'
        } ${
          isDragging
            ? 'border-accent bg-subtle'
            : 'border-edge-strong/70 hover:border-edge-strong bg-panel hover:bg-subtle'
        } ${isUploading ? 'pointer-events-none opacity-80' : ''}`}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
          onChange={handleFileSelect}
          className="hidden"
        />

        <div className="max-w-md mx-auto space-y-2.5">
          <div className="flex items-center justify-center gap-2 text-accent">
            {isUploading ? (
              <Loader2 className="w-5 h-5 animate-spin" aria-hidden="true" />
            ) : (
              <UploadCloud className="w-5 h-5" aria-hidden="true" />
            )}
            <span className="text-sm font-semibold text-ink">
              {isDragging ? 'Drop document here' : 'Drop PDF, PNG, or JPEG here, or browse'}
            </span>
          </div>

          {!compact && (
            <p className="text-xs text-ink-muted">
              Supports native text PDFs and scanned invoices, receipts, forms, and identity documents.
            </p>
          )}

          {isUploading && (
            <div className="space-y-1.5 pt-1">
              <div className="w-full bg-subtle border border-edge rounded-full h-2 overflow-hidden">
                <div
                  className="bg-accent h-full transition-all duration-200 rounded-full"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
              <p className="text-xs text-ink-secondary font-mono tabular-nums font-medium">
                Uploading... {uploadProgress}%
              </p>
            </div>
          )}

          {!compact && (
            <div className="flex flex-wrap items-center justify-center gap-2 pt-1 text-xs text-ink-muted font-mono">
              <span>PDF</span>
              <span>•</span>
              <span>PNG</span>
              <span>•</span>
              <span>JPEG</span>
              <span>•</span>
              <Badge variant="default" size="xs">Max 25 MB</Badge>
            </div>
          )}
        </div>
      </div>

      {/* Error Alert */}
      {errorMessage && (
        <div
          role="alert"
          className="p-3 bg-status-danger-bg border border-status-danger/30 rounded-md flex items-center gap-2.5 text-xs text-status-danger font-medium"
        >
          <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{errorMessage}</span>
        </div>
      )}

      {/* Success Notification Banner */}
      {uploadedDoc && (
        <div className="p-3 bg-status-success-bg border border-status-success/30 rounded-md flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <CheckCircle2 className="w-4 h-4 text-status-success shrink-0" aria-hidden="true" />
            <div className="min-w-0">
              <p className="text-xs font-semibold text-ink truncate">
                Uploaded: {uploadedDoc.filename}
              </p>
              <p className="text-xs text-ink-muted font-mono tabular-nums">
                Document #{uploadedDoc.id} • Status: {uploadedDoc.status}
              </p>
            </div>
          </div>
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
      )}
    </div>
  );
}
