import React, { useState, useEffect, useRef } from 'react';
import { FileText, Download, RefreshCw, AlertCircle, ExternalLink } from 'lucide-react';
import { documentsApi } from '../../services/api';
import { Card } from '../ui/Card';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { useToast } from '../../context/ToastContext';
import { extractApiErrorMessageAsync } from '../../utils/errorMessage';

export function DocumentPreview({ documentId, filename, mimeType }) {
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
    <Card className="p-0 overflow-hidden flex flex-col h-full">
      {/* Header Bar */}
      <div className="p-3.5 px-4 border-b border-slate-800 bg-surface-900 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <FileText className="w-4 h-4 text-brand-400" />
          <span className="text-xs font-semibold text-white">Original Document Canvas</span>
          {mimeType && (
            <Badge variant="brand" size="xs">
              {mimeType.toUpperCase()}
            </Badge>
          )}
        </div>

        <div className="flex items-center gap-2">
          {fileUrl && (
            <Button
              size="xs"
              variant="outline"
              onClick={handleDownload}
              leftIcon={<Download className="w-3.5 h-3.5" />}
            >
              Download File
            </Button>
          )}
          <Button
            size="xs"
            variant="ghost"
            onClick={loadDocumentFile}
            isLoading={isLoading}
            title="Reload canvas"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {/* Canvas Area */}
      <div className="p-4 bg-surface-950/80 flex-1 min-h-[500px] flex items-center justify-center">
        {isLoading ? (
          <div className="text-center space-y-2 text-slate-400 text-xs">
            <RefreshCw className="w-7 h-7 animate-spin mx-auto text-brand-400" />
            <p>Loading document preview...</p>
          </div>
        ) : error ? (
          <div className="text-center space-y-2 text-rose-400 text-xs max-w-sm">
            <AlertCircle className="w-7 h-7 mx-auto text-rose-400" />
            <p className="font-semibold text-white">Preview unavailable</p>
            <p className="text-slate-400">{error}</p>
          </div>
        ) : fileUrl ? (
          isPdf ? (
            <iframe
              src={`${fileUrl}#toolbar=0&navpanes=0`}
              title={filename}
              className="w-full h-[540px] rounded-lg border border-slate-800 bg-white"
            />
          ) : (
            <div className="max-h-[540px] overflow-auto flex items-center justify-center p-2">
              <img
                src={fileUrl}
                alt={filename}
                className="max-h-[500px] w-auto max-w-full rounded-lg object-contain shadow-lg border border-slate-800"
              />
            </div>
          )
        ) : null}
      </div>

      {/* Footer info */}
      <div className="p-2.5 px-4 border-t border-slate-800/80 bg-surface-950/40 flex items-center justify-between text-[11px] text-slate-400">
        <span>Verified Disk Stream</span>
        <span className="font-mono text-slate-300">{filename}</span>
      </div>
    </Card>
  );
}
