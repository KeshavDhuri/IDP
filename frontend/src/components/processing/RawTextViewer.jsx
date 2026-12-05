import React, { useState } from 'react';
import { Copy, Check, Search, FileText, Download } from 'lucide-react';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { useToast } from '../../context/ToastContext';

function HighlightRawText({ text, query }) {
  const clean = (query || '').trim();
  if (!text || !clean) return text;
  const escaped = clean.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const regex = new RegExp(`(${escaped})`, 'gi');
  const lower = clean.toLowerCase();
  return text.split(regex).map((part, i) =>
    part.toLowerCase() === lower ? (
      <mark key={i} className="bg-status-warning-bg text-status-warning rounded px-0.5 font-semibold">
        {part}
      </mark>
    ) : (
      <React.Fragment key={i}>{part}</React.Fragment>
    )
  );
}

export function RawTextViewer({ rawText = '', extractionMethod, processingTimeMs, className = '' }) {
  const [copied, setCopied] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');
  const toast = useToast();

  const handleCopy = () => {
    if (!rawText) return;
    navigator.clipboard.writeText(rawText);
    setCopied(true);
    toast.success('Raw text copied to clipboard.');
    setTimeout(() => setCopied(false), 2000);
  };

  const handleDownload = () => {
    if (!rawText) return;
    const blob = new Blob([rawText], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'extracted_text.txt';
    link.click();
    URL.revokeObjectURL(url);
    toast.info('Extracted text download started.');
  };

  return (
    <div className={`bg-panel border border-edge rounded-lg overflow-hidden flex flex-col h-full ${className}`}>
      {/* Header Bar */}
      <div className="px-4 py-2.5 border-b border-edge bg-subtle flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="flex flex-wrap items-center gap-2">
          <FileText className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
          <span className="text-xs font-semibold text-ink">Raw Extracted Text</span>
          {extractionMethod && (
            <Badge variant="info" size="xs" className="font-mono">
              {extractionMethod}
            </Badge>
          )}
          {processingTimeMs !== undefined && processingTimeMs !== null && (
            <Badge variant="default" size="xs" className="font-mono tabular-nums">
              {processingTimeMs} ms
            </Badge>
          )}
        </div>

        {/* Search & Actions */}
        <div className="flex items-center gap-1.5">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-ink-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" aria-hidden="true" />
            <input
              type="text"
              aria-label="Search raw extracted text"
              placeholder="Search text..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="bg-panel border border-edge-strong/70 rounded-md pl-8 pr-2.5 py-1 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:ring-2 focus:ring-accent-secondary w-36 sm:w-44"
            />
          </div>

          <Button
            size="xs"
            variant="outline"
            onClick={handleCopy}
            disabled={!rawText}
            title="Copy all raw text"
            leftIcon={copied ? <Check className="w-3 h-3 text-status-success" /> : <Copy className="w-3 h-3" />}
          >
            {copied ? 'Copied' : 'Copy'}
          </Button>

          <Button
            size="xs"
            variant="ghost"
            onClick={handleDownload}
            disabled={!rawText}
            aria-label="Download extracted text"
            title="Download .txt"
          >
            <Download className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {/* Raw Text Content */}
      <div className="p-4 bg-canvas font-mono text-xs text-ink-secondary flex-1 overflow-y-auto min-h-[320px] max-h-[540px] lg:max-h-none leading-relaxed whitespace-pre-wrap select-text break-words">
        {rawText ? (
          <HighlightRawText text={rawText} query={searchTerm} />
        ) : (
          <span className="text-ink-muted italic font-sans">No raw text extracted for this document yet.</span>
        )}
      </div>

      {/* Footer Info */}
      <div className="px-4 py-2 border-t border-edge bg-subtle flex items-center justify-between text-[11px] text-ink-muted font-mono tabular-nums shrink-0">
        <span>Characters: {rawText?.length || 0}</span>
        <span>UTF-8 Document Stream</span>
      </div>
    </div>
  );
}
