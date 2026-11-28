import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { UploadCloud, FileText, ShieldCheck, Zap, Layers, ArrowRight, Play, Cpu } from 'lucide-react';
import { UploadDropzone } from '../components/documents/UploadDropzone';
import { Card } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import { jobsApi, systemApi } from '../services/api';
import { useToast } from '../context/ToastContext';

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
      const msg =
        err.response?.data?.error?.message ||
        err.response?.data?.message ||
        err.message ||
        'Could not queue processing job.';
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
    <div className="max-w-4xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="space-y-1">
          <h2 className="text-lg sm:text-xl font-bold text-white tracking-tight">
            Upload Documents
          </h2>
          <p className="text-xs text-slate-400">
            Upload documents for automated background extraction, classification, validation, and workflow routing.
          </p>
        </div>
      </div>

      {/* Pipeline Options Bar */}
      <Card className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-surface-900 border-slate-800">
        <label className="flex items-center gap-2.5 text-xs text-slate-200 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={autoStartProcessing}
            onChange={(e) => setAutoStartProcessing(e.target.checked)}
            className="rounded border-slate-700 bg-surface-950 text-brand-500 focus:ring-brand-500"
          />
          <span className="font-medium">Automatically queue unified processing job after upload</span>
        </label>

        <div className="flex items-center gap-2 text-xs">
          <span className="text-slate-400 flex items-center gap-1">
            <Cpu className="w-3.5 h-3.5 text-brand-400" />
            Mode:
          </span>
          <div className="inline-flex items-center rounded-lg border border-slate-700/80 bg-surface-950 p-0.5 text-[11px]">
            <button
              type="button"
              disabled={!aiReady}
              title={aiReady ? 'Hybrid rule-based + AI extraction' : 'AI disabled or unavailable'}
              onClick={() => setExtractionMode('hybrid')}
              className={`px-2 py-1 rounded-md font-medium transition-colors ${
                extractionMode === 'hybrid' && aiReady
                  ? 'bg-brand-600 text-white'
                  : aiReady
                  ? 'text-slate-300 hover:text-white'
                  : 'text-slate-600 cursor-not-allowed'
              }`}
            >
              Hybrid
            </button>
            <button
              type="button"
              onClick={() => setExtractionMode('rule_based')}
              className={`px-2 py-1 rounded-md font-medium transition-colors ${
                extractionMode === 'rule_based'
                  ? 'bg-slate-700 text-white'
                  : 'text-slate-300 hover:text-white'
              }`}
            >
              Rule-Based
            </button>
            <button
              type="button"
              disabled={!aiReady}
              title={aiReady ? 'AI-assisted extraction' : 'AI disabled or unavailable'}
              onClick={() => setExtractionMode('ai')}
              className={`px-2 py-1 rounded-md font-medium transition-colors ${
                extractionMode === 'ai' && aiReady
                  ? 'bg-brand-600 text-white'
                  : aiReady
                  ? 'text-slate-300 hover:text-white'
                  : 'text-slate-600 cursor-not-allowed'
              }`}
            >
              AI
            </button>
          </div>
        </div>
      </Card>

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
                Document #{lastUploadedDoc.id} •{' '}
                {submittedJob
                  ? `Job #${submittedJob.id} (${submittedJob.status}, ${submittedJob.requested_extraction_mode})`
                  : 'Ready for automated pipeline execution'}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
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

      {/* Extraction Pipeline Rules & Specs */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2">
        <Card className="space-y-2 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-brand-300">
            <Zap className="w-4 h-4 text-brand-400" /> Unified Pipeline
          </div>
          <p className="text-xs text-slate-400">
            Durable database-backed background jobs coordinate OCR, layout, classification, extraction, and routing.
          </p>
        </Card>

        <Card className="space-y-2 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-emerald-300">
            <ShieldCheck className="w-4 h-4 text-emerald-400" /> Verified Storage
          </div>
          <p className="text-xs text-slate-400">
            Magic byte verification prevents executable spoofing and enforces 25 MB upload boundaries.
          </p>
        </Card>

        <Card className="space-y-2 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-purple-300">
            <Layers className="w-4 h-4 text-purple-400" /> Structured & Review-Safe
          </div>
          <p className="text-xs text-slate-400">
            Evidence-verified fields, validation checks, and protected human edits/approvals across retries.
          </p>
        </Card>
      </div>
    </div>
  );
}
