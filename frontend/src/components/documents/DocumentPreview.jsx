import React, { useState, useEffect, useRef } from 'react';
import { FileText, Download, RefreshCw, AlertCircle, ExternalLink } from 'lucide-react';
import { documentsApi } from '../../services/api';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { Skeleton } from '../ui/Skeleton';
import { useToast } from '../../context/ToastContext';
import { extractApiErrorMessageAsync } from '../../utils/errorMessage';

export function DocumentPreview({ documentId, filename, mimeType, className = '' }) {
  const [fileUrl, setFileUrl] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);
  const activeUrlRef = useRef(null);
  const toast = useToast();

  const revokeActiveUrl = () => {
    if (activeUrlRef.current) {
      URL.revokeObjectURL(activeUrlRef.current);
      activeUrlRef.current = null;
    }
  };

  const loadDocumentFile = async () => {
    if (!documentId) return;
    setIsLoading(true);
    setError(null);

    try {
      const blob = await documentsApi.getFileBlob(documentId);
      const url = URL.createObjectURL(blob);
      revokeActiveUrl();
      activeUrlRef.current = url;
      setFileUrl(url);
    } catch (err) {
      const msg = await extractApiErrorMessageAsync(err, 'Failed to load document preview.');
      setError(msg);
      toast.error(msg);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadDocumentFile();
    return () => {
      revokeActiveUrl();
    };
  }, [documentId]);

  const handleDownload = () => {
    if (!fileUrl) return;
    const a = window.document.createElement('a');
    a.href = fileUrl;
    a.download = filename || 'document';
    a.click();
    toast.info('Document download initiated.');
  };

  const isPdf = mimeType === 'application/pdf' || filename?.toLowerCase().endsWith('.pdf');

  return (
    <div className={`bg-panel border border-edge rounded-lg overflow-hidden flex flex-col h-full ${className}`}>
      {/* Header Bar */}
      <div className="px-4 py-2.5 border-b border-edge bg-subtle flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <FileText className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
          <span className="text-xs font-semibold text-ink">Document Canvas</span>
          {mimeType && (
            <Badge variant="default" size="xs" className="font-mono">
              {mimeType.toUpperCase()}
            </Badge>
          )}
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {fileUrl && (
            <>
              <a
                href={fileUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1.5 min-h-[28px] font-medium rounded-md border border-edge-strong/70 bg-panel text-ink hover:bg-hover hover:border-edge-strong transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary"
              >
                <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Open</span>
              </a>
              <Button
                size="xs"
                variant="outline"
                onClick={handleDownload}
                leftIcon={<Download className="w-3.5 h-3.5" />}
              >
                Download
              </Button>
            </>
          )}
          <Button
            size="xs"
            variant="ghost"
            onClick={loadDocumentFile}
            isLoading={isLoading}
            aria-label="Reload document preview"
            title="Reload document preview"
          >
            {!isLoading && <RefreshCw className="w-3.5 h-3.5" />}
          </Button>
        </div>
      </div>

      {/* Warm Archival Canvas Tray */}
      <div className="p-3 sm:p-4 bg-shell flex-1 min-h-[380px] lg:min-h-0 flex flex-col items-center justify-center gap-2.5 overflow-auto">
        {isLoading ? (
          <div className="w-full max-w-md space-y-3 text-center">
            <Skeleton className="h-[340px] w-full rounded-md" />
            <p className="text-xs text-ink-muted">Loading document preview...</p>
          </div>
        ) : error ? (
          <div
            role="alert"
            className="p-4 rounded-md bg-status-danger-bg border border-status-danger/30 text-center space-y-2 text-xs max-w-sm"
          >
            <AlertCircle className="w-6 h-6 mx-auto text-status-danger" aria-hidden="true" />
            <p className="font-semibold text-ink">Preview unavailable</p>
            <p className="text-status-danger">{error}</p>
          </div>
        ) : fileUrl ? (
          isPdf ? (
            <>
              <div className="w-full flex-1 min-h-[360px] lg:min-h-0">
                <iframe
                  src={`${fileUrl}#view=FitH&toolbar=0&navpanes=0`}
                  title={filename || 'Document preview'}
                  className="w-full h-[460px] lg:h-full rounded-md border border-edge bg-white"
                />
              </div>
              <div className="w-full md:hidden px-3 py-2 rounded-md bg-panel border border-edge flex flex-wrap items-center justify-between gap-2 text-xs text-ink-secondary">
                <span>Embedded PDF viewer limited on narrow screens?</span>
                <div className="flex items-center gap-2">
                  <a
                    href={fileUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="font-semibold text-accent hover:underline"
                  >
                    Open PDF
                  </a>
                  <button
                    type="button"
                    onClick={handleDownload}
                    className="font-semibold text-ink hover:underline"
                  >
                    Download
                  </button>
                </div>
              </div>
            </>
          ) : (
            <div className="max-h-full w-full overflow-auto flex items-center justify-center p-1">
              <img
                src={fileUrl}
                alt={filename || 'Document image preview'}
                className="max-h-[540px] lg:max-h-full w-auto max-w-full rounded-md object-contain border border-edge bg-panel"
              />
            </div>
          )
        ) : null}
      </div>

      {/* Footer info */}
      <div className="px-4 py-2 border-t border-edge bg-subtle flex items-center justify-between gap-2 text-xs text-ink-muted shrink-0">
        <span>Verified Disk Stream</span>
        <span className="font-mono text-ink-secondary truncate max-w-[240px]" title={filename}>
          {filename}
        </span>
      </div>
    </div>
  );
}
