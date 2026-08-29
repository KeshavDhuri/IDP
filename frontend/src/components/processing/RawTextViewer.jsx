import React, { useState } from 'react';
import { Copy, Check, Search, FileText, Download } from 'lucide-react';
import { Card } from '../ui/Card';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { useToast } from '../../context/ToastContext';

export function RawTextViewer({ rawText = '', extractionMethod, processingTimeMs }) {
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
    <Card className="p-0 overflow-hidden flex flex-col h-full">
      {/* Header Bar */}
      <div className="p-3.5 px-4 border-b border-slate-800 bg-surface-900 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <FileText className="w-4 h-4 text-brand-400" />
          <span className="text-xs font-semibold text-white">Raw Extracted Text</span>
          {extractionMethod && (
            <Badge variant="brand" size="xs">
              {extractionMethod}
            </Badge>
          )}
          {processingTimeMs !== undefined && (
            <Badge variant="default" size="xs">
              {processingTimeMs} ms
            </Badge>
          )}
        </div>

        {/* Search & Actions */}
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5 pointer-events-none" />
            <input
              type="text"
              placeholder="Search text..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="bg-surface-950/80 border border-slate-800 rounded-lg pl-8 pr-3 py-1 text-xs text-slate-200 placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-brand-500 w-36 sm:w-44"
            />
          </div>

          <Button
            size="xs"
            variant="outline"
            onClick={handleCopy}
            title="Copy all raw text"
            leftIcon={copied ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
          >
            {copied ? 'Copied' : 'Copy'}
          </Button>

          <Button
            size="xs"
            variant="ghost"
            onClick={handleDownload}
            title="Download .txt"
          >
            <Download className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {/* Raw Text Content */}
      <div className="p-4 bg-surface-950/80 font-mono text-xs text-slate-300 overflow-y-auto max-h-[500px] leading-relaxed whitespace-pre-wrap select-text">
        {rawText ? (
          searchTerm ? (
            rawText.split(new RegExp(`(${searchTerm})`, 'gi')).map((part, i) =>
              part.toLowerCase() === searchTerm.toLowerCase() ? (
                <mark key={i} className="bg-brand-500/40 text-white rounded px-0.5 font-bold">
                  {part}
                </mark>
              ) : (
                part
              )
            )
          ) : (
            rawText
          )
        ) : (
          <span className="text-slate-400 italic">No raw text extracted for this document yet.</span>
        )}
      </div>

      {/* Footer Info */}
      <div className="p-2.5 px-4 border-t border-slate-800/80 bg-surface-950/40 flex items-center justify-between text-[11px] text-slate-400">
        <span>Character Count: {rawText?.length || 0}</span>
        <span>UTF-8 Document Stream</span>
      </div>
    </Card>
  );
}
