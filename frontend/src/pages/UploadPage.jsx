import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { FileText, ArrowRight, Play, Cpu } from 'lucide-react';
import { UploadDropzone } from '../components/documents/UploadDropzone';
import { Card } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import { jobsApi, systemApi } from '../services/api';
import { useToast } from '../context/ToastContext';
import { extractApiErrorMessage } from '../utils/errorMessage';

export function UploadPage() {
  const [lastUploadedDoc, setLastUploadedDoc] = useState(null);
  const [autoStartProcessing, setAutoStartProcessing] = useState(true);
  const [extractionMode, setExtractionMode] = useState('rule_based');
  const [aiStatus, setAiStatus] = useState({ enabled: false, provider_available: false, default_mode: 'rule_based' });
  const [isSubmittingJob, setIsSubmittingJob] = useState(false);
  const [submittedJob, setSubmittedJob] = useState(null);
  const navigate = useNavigate();
  const toast = useToast();

  useEffect(() => {
    let active = true;
    systemApi
      .getStatus()
      .then((res) => {
        if (!active || !res?.ai) return;
        setAiStatus(res.ai);
        const aiReady = Boolean(res.ai.enabled && res.ai.provider_available);
        setExtractionMode(aiReady ? res.ai.default_mode || 'hybrid' : 'rule_based');
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const aiReady = Boolean(aiStatus?.enabled && aiStatus?.provider_available);

  const startAutomatedJob = async (doc) => {
    if (!doc?.id) return;
    setIsSubmittingJob(true);
    try {
      const job = await jobsApi.submitForDocument(doc.id, {
        extraction_mode: extractionMode,
      });
      setSubmittedJob(job);
      toast.success(`Background processing job #${job.id} queued (${job.requested_extraction_mode}).`);
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Could not queue processing job.');
      toast.error(msg);
    } finally {
      setIsSubmittingJob(false);
    }
  };

  const handleUploadSuccess = async (doc) => {
    setLastUploadedDoc(doc);
    setSubmittedJob(null);
    if (autoStartProcessing && doc?.id) {
      await startAutomatedJob(doc);
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-5">
      {/* Editorial Header */}
      <div className="pb-4 border-b border-edge">
        <h1 className="font-serif text-2xl sm:text-3xl font-bold text-ink tracking-tight">
          Upload Documents
        </h1>
        <p className="text-xs text-ink-muted mt-1">
          Ingest documents for background OCR, classification, structured extraction, and workflow routing.
        </p>
      </div>

      {/* Pipeline Options Bar */}
      <Card className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <label className="flex items-center gap-2.5 text-xs text-ink-secondary cursor-pointer select-none">
          <input
            type="checkbox"
            checked={autoStartProcessing}
            onChange={(e) => setAutoStartProcessing(e.target.checked)}
            className="rounded border-edge-strong bg-panel text-accent focus:ring-accent-secondary"
          />
          <span className="font-medium">Automatically queue unified processing job after upload</span>
        </label>

        <div className="flex items-center gap-2 text-xs">
          <span className="text-ink-muted inline-flex items-center gap-1">
            <Cpu className="w-3.5 h-3.5 text-accent" aria-hidden="true" />
            <span>Mode:</span>
          </span>
          <div
            role="group"
            aria-label="Extraction mode"
            className="inline-flex items-center rounded-md border border-edge bg-subtle p-0.5 text-xs"
          >
            <button
              type="button"
              disabled={!aiReady}
              title={aiReady ? 'Hybrid rule-based + AI extraction' : 'AI disabled or unavailable'}
              onClick={() => setExtractionMode('hybrid')}
              className={`px-2.5 py-1 rounded font-medium transition-colors duration-150 ${
                extractionMode === 'hybrid' && aiReady
                  ? 'bg-accent text-on-accent font-semibold'
                  : aiReady
                    ? 'text-ink-secondary hover:text-ink'
                    : 'text-ink-muted opacity-50 cursor-not-allowed'
              }`}
            >
              Hybrid
            </button>
            <button
              type="button"
              onClick={() => setExtractionMode('rule_based')}
              className={`px-2.5 py-1 rounded font-medium transition-colors duration-150 ${
                extractionMode === 'rule_based'
                  ? 'bg-panel text-ink border border-edge font-semibold'
                  : 'text-ink-secondary hover:text-ink'
              }`}
            >
              Rule-Based
            </button>
            <button
              type="button"
              disabled={!aiReady}
              title={aiReady ? 'AI-assisted extraction' : 'AI disabled or unavailable'}
              onClick={() => setExtractionMode('ai')}
              className={`px-2.5 py-1 rounded font-medium transition-colors duration-150 ${
                extractionMode === 'ai' && aiReady
                  ? 'bg-accent text-on-accent font-semibold'
                  : aiReady
                    ? 'text-ink-secondary hover:text-ink'
                    : 'text-ink-muted opacity-50 cursor-not-allowed'
              }`}
            >
              AI
            </button>
          </div>
        </div>
      </Card>

      {/* Main Upload Dropzone */}
      <UploadDropzone onUploadSuccess={handleUploadSuccess} />

      {/* Completed Upload Follow-Up */}
      {lastUploadedDoc && (
        <Card className="p-4 bg-subtle flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <FileText className="w-5 h-5 text-accent shrink-0" aria-hidden="true" />
            <div className="min-w-0">
              <h2 className="text-sm font-semibold text-ink truncate">
                {lastUploadedDoc.filename} is ready
              </h2>
              <p className="text-xs text-ink-muted font-mono tabular-nums">
                Document #{lastUploadedDoc.id} •{' '}
                {submittedJob
                  ? `Job #${submittedJob.id} (${submittedJob.status}, ${submittedJob.requested_extraction_mode})`
                  : 'Ready for pipeline execution'}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {!submittedJob && (
              <Button
                size="sm"
                variant="outline"
                isLoading={isSubmittingJob}
                onClick={() => startAutomatedJob(lastUploadedDoc)}
                leftIcon={<Play className="w-3.5 h-3.5" />}
              >
                Start Automated Processing
              </Button>
            )}
            <Button
              size="sm"
              variant="primary"
              onClick={() => navigate(`/documents/${lastUploadedDoc.id}`)}
              rightIcon={<ArrowRight className="w-4 h-4" />}
            >
              Open Document Workspace
            </Button>
          </div>
        </Card>
      )}

      {/* Flat 3-Column Ingestion Guarantees */}
      <Card className="p-0 overflow-hidden grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x divide-edge">
        <div className="p-4 space-y-1">
          <p className="text-xs font-semibold text-ink">Unified Pipeline</p>
          <p className="text-xs text-ink-muted">
            Durable database-backed background jobs coordinate OCR, layout, classification, and routing.
          </p>
        </div>
        <div className="p-4 space-y-1">
          <p className="text-xs font-semibold text-ink">Verified Storage</p>
          <p className="text-xs text-ink-muted">
            Magic-byte inspection blocks spoofed extensions and enforces the 25 MB upload limit.
          </p>
        </div>
        <div className="p-4 space-y-1">
          <p className="text-xs font-semibold text-ink">Review-Safe State</p>
          <p className="text-xs text-ink-muted">
            Grounded fields, validation checks, and human edits/approvals remain protected across retries.
          </p>
        </div>
      </Card>
    </div>
  );
}
