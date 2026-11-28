import React, { useState, useEffect } from 'react';
import {
  BarChart3,
  Calendar,
  Download,
  FileSpreadsheet,
  FileText,
  RefreshCw,
  AlertCircle,
  CheckCircle2,
  Clock,
  ShieldCheck,
  Sparkles,
  GitBranch,
  Cpu,
  AlertTriangle,
} from 'lucide-react';
import { analyticsApi, reportsApi, exportsApi } from '../services/api';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { MetricCard } from '../components/dashboard/MetricCard';
import { HorizontalBarChart, TrendBarChart } from '../components/analytics/AnalyticsCharts';
import { getCategoryMeta } from '../components/classification/DocumentTypeBadge';
import { WORKFLOW_STATUS_META } from '../components/workflows/WorkflowBadge';
import { useToast } from '../context/ToastContext';

const RANGE_OPTIONS = [
  { value: 'today', label: 'Today' },
  { value: '7d', label: 'Last 7 Days' },
  { value: '30d', label: 'Last 30 Days' },
  { value: '90d', label: 'Last 90 Days' },
  { value: 'all', label: 'All Time' },
  { value: 'custom', label: 'Custom Range' },
];

const REPORT_TYPES = [
  { value: 'inventory', label: 'Document Inventory Report' },
  { value: 'processing', label: 'Document Processing Report' },
  { value: 'classification', label: 'Classification Report' },
  { value: 'workflows', label: 'Workflow Summary Report' },
  { value: 'reviews', label: 'Human Review Report' },
];

function formatDurationSeconds(seconds) {
  if (seconds === null || seconds === undefined) return 'N/A';
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  const mins = seconds / 60;
  if (mins < 60) return `${mins.toFixed(1)}m`;
  return `${(mins / 60).toFixed(1)}h`;
}

function formatMs(ms) {
  if (ms === null || ms === undefined) return 'N/A';
  return `${Number(ms).toFixed(1)} ms`;
}

export function AnalyticsPage() {
  const [rangePreset, setRangePreset] = useState('30d');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [reportType, setReportType] = useState('inventory');

  const [overview, setOverview] = useState(null);
  const [trends, setTrends] = useState([]);
  const [exportHistory, setExportHistory] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState(null);
  const [exportingFormat, setExportingFormat] = useState(null);

  const toast = useToast();

  const buildQueryParams = () => {
    if (rangePreset === 'custom') {
      return { range: 'custom', start_date: startDate, end_date: endDate };
    }
    return { range: rangePreset };
  };

  const loadAnalytics = async () => {
    if (rangePreset === 'custom') {
      if (!startDate || !endDate) {
        setErrorMessage('Select both start and end dates for a custom range.');
        return;
      }
      if (startDate > endDate) {
        setErrorMessage('Start date cannot be after end date.');
        return;
      }
    }

    try {
      setIsLoading(true);
      setErrorMessage(null);
      const params = buildQueryParams();
      const [ovData, trData, histData] = await Promise.all([
        analyticsApi.getOverview(params),
        analyticsApi.getTrends(params),
        exportsApi.getHistory({ skip: 0, limit: 15 }).catch(() => ({ history: [] })),
      ]);
      setOverview(ovData);
      setTrends(trData.trends || []);
      setExportHistory(histData.history || []);
    } catch (err) {
      const msg =
        err.response?.data?.error?.message ||
        err.response?.data?.message ||
        'Failed to load analytics data.';
      setErrorMessage(msg);
      toast.error(msg);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (rangePreset !== 'custom') {
      loadAnalytics();
    }
  }, [rangePreset]);

  const handleExport = async (format) => {
    if (rangePreset === 'custom' && (!startDate || !endDate || startDate > endDate)) {
      toast.error('Please enter a valid custom date range before exporting.');
      return;
    }

    setExportingFormat(format);
    try {
      const { blob, filename } = await reportsApi.exportReport({
        format,
        reportType,
        range: rangePreset,
        startDate,
        endDate,
      });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
      toast.success(`Downloaded ${filename}`);
    } catch (err) {
      const msg =
        err.response?.data?.error?.message ||
        err.response?.data?.message ||
        `Failed to export ${format.toUpperCase()} report.`;
      toast.error(msg);
    } finally {
      setExportingFormat(null);
    }
  };

  const docs = overview?.documents;
  const proc = overview?.processing;
  const cls = overview?.classification;
  const wf = overview?.workflows;
  const rev = overview?.reviews;

  const classificationItems = (cls?.distribution || []).map((item) => ({
    label: getCategoryMeta(item.category).label,
    value: item.count,
    secondary: item.avg_confidence !== null ? `${Math.round(item.avg_confidence * 100)}% avg` : null,
  }));

  const workflowStatusItems = Object.entries(wf?.status_counts || {})
    .filter(([, count]) => count > 0)
    .map(([statusKey, count]) => ({
      label: WORKFLOW_STATUS_META[statusKey]?.label || statusKey,
      value: count,
    }));

  const queueItems = (wf?.queue_distribution || []).map((q) => ({
    label: q.queue_name,
    value: q.count,
  }));

  const methodItems = (proc?.by_method || []).map((m) => ({
    label: m.method.toUpperCase(),
    value: m.count,
    secondary: m.avg_extraction_time_ms !== null ? formatMs(m.avg_extraction_time_ms) : null,
  }));

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold text-white tracking-tight">
            Analytics, Reporting & Operational Monitoring
          </h2>
          <p className="text-xs text-slate-400">
            Real-time SQL metrics across document processing, classification confidence, routing queues, and HITL reviews.
          </p>
        </div>

        {/* Date Range + Export Toolbar */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5">
            <Calendar className="w-3.5 h-3.5 text-brand-400" />
            <select
              aria-label="Analytics date range"
              value={rangePreset}
              onChange={(e) => setRangePreset(e.target.value)}
              className="bg-transparent text-xs text-slate-200 focus:outline-none"
            >
              {RANGE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value} className="bg-surface-900">
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          {rangePreset === 'custom' && (
            <div className="flex flex-wrap items-center gap-1.5">
              <input
                type="date"
                aria-label="Start date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200"
              />
              <span className="text-xs text-slate-400">to</span>
              <input
                type="date"
                aria-label="End date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="bg-surface-900 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200"
              />
              <Button size="xs" variant="primary" onClick={loadAnalytics} isLoading={isLoading}>
                Apply
              </Button>
            </div>
          )}

          <Button
            size="sm"
            variant="outline"
            onClick={loadAnalytics}
            isLoading={isLoading}
            title="Refresh metrics"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {/* Report Export Bar */}
      <Card className="p-4 flex flex-col md:flex-row items-start md:items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-lg bg-brand-500/10 border border-brand-500/30 text-brand-400">
            <Download className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-xs font-semibold text-white">Downloadable Operational Reports</h3>
            <p className="text-[11px] text-slate-400">
              Export tenant-scoped metrics respecting the active date filter without exposing raw text.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Report type"
            value={reportType}
            onChange={(e) => setReportType(e.target.value)}
            className="bg-surface-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500"
          >
            {REPORT_TYPES.map((rt) => (
              <option key={rt.value} value={rt.value}>
                {rt.label}
              </option>
            ))}
          </select>

          <Button
            size="xs"
            variant="outline"
            isLoading={exportingFormat === 'csv'}
            onClick={() => handleExport('csv')}
            leftIcon={<FileSpreadsheet className="w-3.5 h-3.5 text-emerald-400" />}
          >
            Export CSV
          </Button>
          <Button
            size="xs"
            variant="primary"
            isLoading={exportingFormat === 'pdf'}
            onClick={() => handleExport('pdf')}
            leftIcon={<FileText className="w-3.5 h-3.5" />}
          >
            Export PDF
          </Button>
        </div>
      </Card>

      {/* Error State */}
      {errorMessage && (
        <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 flex items-center gap-3 text-xs text-rose-300">
          <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      )}

      {isLoading && !overview ? (
        <div className="p-16 text-center text-xs text-slate-400 space-y-2">
          <RefreshCw className="w-7 h-7 animate-spin mx-auto text-brand-400" />
          <p>Aggregating operational metrics...</p>
        </div>
      ) : (
        <>
          {/* Top KPI Row */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <MetricCard
              title="Total Documents"
              value={docs?.total_documents ?? 0}
              subtitle={`${docs?.processed_documents ?? 0} processed • ${docs?.failed_documents ?? 0} failed`}
              icon={FileText}
              variant="brand"
            />
            <MetricCard
              title="Processing Success Rate"
              value={proc?.success_rate !== null && proc?.success_rate !== undefined ? `${proc.success_rate}%` : 'N/A'}
              subtitle={`Avg latency: ${formatMs(proc?.avg_processing_time_ms)}`}
              icon={Cpu}
              variant="emerald"
            />
            <MetricCard
              title="Avg Class Confidence"
              value={
                cls?.avg_confidence !== null && cls?.avg_confidence !== undefined
                  ? `${Math.round(cls.avg_confidence * 100)}%`
                  : 'N/A'
              }
              subtitle={`${cls?.high_confidence_count ?? 0} high • ${cls?.low_confidence_count ?? 0} low`}
              icon={Sparkles}
              variant="purple"
            />
            <MetricCard
              title="Awaiting Human Review"
              value={rev?.documents_awaiting_review ?? 0}
              subtitle={`${rev?.fields_requiring_review ?? 0} fields flagged • ${rev?.fields_edited ?? 0} edited`}
              icon={AlertTriangle}
              variant="amber"
            />
          </div>

          {/* Processing Trends & Extraction Method Breakdown */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card className="p-5 space-y-4 lg:col-span-2">
              <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                <div>
                  <h3 className="text-sm font-semibold text-white">
                    Processing & Pipeline Activity Trends
                  </h3>
                  <p className="text-xs text-slate-400">
                    Daily uploads, processing completions, failures, and completed workflows
                  </p>
                </div>
                <Badge variant="brand" size="xs">
                  {proc?.total_processing_attempts ?? 0} Attempts
                </Badge>
              </div>
              <TrendBarChart
                data={trends}
                series={[
                  { key: 'uploads', label: 'Uploads', color: '#6366f1' },
                  { key: 'processing_completed', label: 'Processed', color: '#10b981' },
                  { key: 'processing_failed', label: 'Failed', color: '#f43f5e' },
                  { key: 'workflows_completed', label: 'Workflows Done', color: '#0ea5e9' },
                ]}
              />
            </Card>

            <Card className="p-5 space-y-4">
              <div className="border-b border-slate-800 pb-3">
                <h3 className="text-sm font-semibold text-white">OCR vs Native PDF Usage</h3>
                <p className="text-xs text-slate-400">
                  Extraction method split and mean execution duration
                </p>
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
                  <span className="text-[11px] text-slate-400 block">Native PDF</span>
                  <span className="text-base font-bold font-mono text-white">
                    {proc?.native_pdf_documents ?? 0}
                  </span>
                </div>
                <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
                  <span className="text-[11px] text-slate-400 block">Tesseract OCR</span>
                  <span className="text-base font-bold font-mono text-white">
                    {proc?.ocr_documents ?? 0}
                  </span>
                </div>
              </div>
              <HorizontalBarChart
                items={methodItems}
                emptyMessage="No extraction records in range."
              />
              <div className="pt-2 border-t border-slate-800/70 flex justify-between text-[11px] text-slate-400">
                <span>Avg Extraction Time:</span>
                <span className="font-mono text-slate-200">{formatMs(proc?.avg_extraction_time_ms)}</span>
              </div>
            </Card>
          </div>

          {/* Classification & Workflow Distribution */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card className="p-5 space-y-4">
              <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                <div>
                  <h3 className="text-sm font-semibold text-white">
                    Classification Category Distribution
                  </h3>
                  <p className="text-xs text-slate-400">
                    Category volume, confidence, and human overrides
                  </p>
                </div>
                <Badge variant="purple" size="xs">
                  {cls?.human_corrected_count ?? 0} Verified
                </Badge>
              </div>

              <div className="grid grid-cols-3 gap-2 text-xs">
                <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
                  <span className="text-[10px] text-slate-400 block">Classified</span>
                  <span className="text-sm font-bold font-mono text-white">
                    {cls?.total_classified ?? 0}
                  </span>
                </div>
                <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
                  <span className="text-[10px] text-slate-400 block">Needs Review</span>
                  <span className="text-sm font-bold font-mono text-amber-300">
                    {cls?.needs_review_count ?? 0}
                  </span>
                </div>
                <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
                  <span className="text-[10px] text-slate-400 block">Overridden</span>
                  <span className="text-sm font-bold font-mono text-emerald-300">
                    {cls?.overridden_category_count ?? 0}
                  </span>
                </div>
              </div>

              <HorizontalBarChart
                items={classificationItems}
                emptyMessage="No classification records in range."
              />
            </Card>

            <Card className="p-5 space-y-4">
              <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                <div>
                  <h3 className="text-sm font-semibold text-white">
                    Workflow Status & Queue Workload
                  </h3>
                  <p className="text-xs text-slate-400">
                    Active queue distribution and workflow lifecycle timing
                  </p>
                </div>
                <Badge variant="info" size="xs">
                  {wf?.total_in_workflows ?? 0} Routed
                </Badge>
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
                  <span className="text-[10px] text-slate-400 block">Avg Wait in Review</span>
                  <span className="text-sm font-bold font-mono text-white">
                    {formatDurationSeconds(wf?.avg_time_awaiting_review_seconds)}
                  </span>
                </div>
                <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
                  <span className="text-[10px] text-slate-400 block">Avg Completion Time</span>
                  <span className="text-sm font-bold font-mono text-white">
                    {formatDurationSeconds(wf?.avg_completion_time_seconds)}
                  </span>
                </div>
              </div>

              <HorizontalBarChart
                items={queueItems}
                emptyMessage="No workflow queue assignments in range."
              />

              {workflowStatusItems.length > 0 && (
                <div className="pt-3 border-t border-slate-800/70 flex flex-wrap gap-2">
                  {workflowStatusItems.map((st) => (
                    <Badge key={st.label} variant="default" size="xs">
                      {st.label}: {st.value}
                    </Badge>
                  ))}
                </div>
              )}
            </Card>
          </div>

          {/* Human Review Analytics & Bottlenecks */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card className="p-5 space-y-4">
              <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                <div>
                  <h3 className="text-sm font-semibold text-white">
                    Human-in-the-Loop Review Workload
                  </h3>
                  <p className="text-xs text-slate-400">
                    Field validations, edits, reviewer approvals, and common validation failures
                  </p>
                </div>
                <span className="text-[11px] font-mono text-slate-400">
                  Avg review: {formatDurationSeconds(rev?.avg_review_completion_time_seconds)}
                </span>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
                <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
                  <span className="text-[10px] text-slate-400 block">Fields Approved</span>
                  <span className="text-sm font-bold font-mono text-emerald-300">
                    {rev?.fields_approved ?? 0}
                  </span>
                </div>
                <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
                  <span className="text-[10px] text-slate-400 block">Fields Edited</span>
                  <span className="text-sm font-bold font-mono text-purple-300">
                    {rev?.fields_edited ?? 0}
                  </span>
                </div>
                <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
                  <span className="text-[10px] text-slate-400 block">Docs Approved / Rejected</span>
                  <span className="text-sm font-bold font-mono text-white">
                    {rev?.documents_approved ?? 0} / {rev?.documents_rejected ?? 0}
                  </span>
                </div>
              </div>

              <div className="space-y-2">
                <span className="text-[10px] uppercase tracking-wider font-mono text-slate-400">
                  Common Validation Failures
                </span>
                {!rev?.common_validation_failures || rev.common_validation_failures.length === 0 ? (
                  <p className="text-xs text-slate-400 py-3">
                    No validation failures recorded in this period.
                  </p>
                ) : (
                  <div className="divide-y divide-slate-800/60 border border-slate-800 rounded-xl overflow-hidden">
                    {rev.common_validation_failures.map((item, idx) => (
                      <div
                        key={`${item.field_name}-${idx}`}
                        className="p-2.5 bg-surface-950/50 flex items-center justify-between gap-2 text-xs"
                      >
                        <div className="min-w-0">
                          <span className="font-mono font-semibold text-amber-300">
                            {item.field_name}
                          </span>
                          <p className="text-[11px] text-slate-400 truncate">
                            {item.validation_message}
                          </p>
                        </div>
                        <Badge variant="warning" size="xs">
                          {item.failure_count}
                        </Badge>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </Card>

            <Card className="p-5 space-y-4">
              <div className="border-b border-slate-800 pb-3">
                <h3 className="text-sm font-semibold text-white">Workflow Queue Bottlenecks</h3>
                <p className="text-xs text-slate-400">
                  Queues holding pending, awaiting-review, or failed documents
                </p>
              </div>

              {!wf?.bottlenecks || wf.bottlenecks.length === 0 ? (
                <div className="py-10 text-center text-xs text-slate-400 space-y-1">
                  <CheckCircle2 className="w-6 h-6 text-emerald-400 mx-auto" />
                  <p className="font-semibold text-slate-300">No workflow bottlenecks detected</p>
                  <p>No queues currently have waiting or failed workflows.</p>
                </div>
              ) : (
                <div className="overflow-x-auto border border-slate-800 rounded-xl">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-slate-800 bg-surface-950/60 text-slate-400 uppercase text-[10px]">
                        <th className="py-2.5 px-3">Queue</th>
                        <th className="py-2.5 px-3">Waiting</th>
                        <th className="py-2.5 px-3">Review</th>
                        <th className="py-2.5 px-3">Failed</th>
                        <th className="py-2.5 px-3">Avg Age</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {wf.bottlenecks.map((b) => (
                        <tr key={b.queue_name} className="bg-surface-950/30">
                          <td className="py-2.5 px-3 font-medium text-slate-200">{b.queue_name}</td>
                          <td className="py-2.5 px-3 font-mono text-white">{b.waiting_count}</td>
                          <td className="py-2.5 px-3 font-mono text-amber-300">{b.awaiting_review_count}</td>
                          <td className="py-2.5 px-3 font-mono text-rose-300">{b.failed_count}</td>
                          <td className="py-2.5 px-3 font-mono text-slate-400">
                            {formatDurationSeconds(b.avg_age_seconds)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>

          {/* Structured Data Export Audit History (Phase 16) */}
          <Card className="p-5 space-y-4">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-sm font-semibold text-white">Structured Data Export History</h3>
                <p className="text-xs text-slate-400">
                  Metadata audit log of recent CSV, JSON, and Excel (.xlsx) extraction exports (no document content stored)
                </p>
              </div>
              <Button size="xs" variant="outline" onClick={loadAnalytics} leftIcon={<RefreshCw className="w-3 h-3" />}>
                Refresh
              </Button>
            </div>

            {exportHistory.length === 0 ? (
              <p className="text-xs text-slate-400 py-4 text-center">
                No structured data exports recorded yet. Export documents from the Repository or Document Workspace.
              </p>
            ) : (
              <div className="overflow-x-auto border border-slate-800 rounded-xl">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-slate-800 bg-surface-950/60 text-slate-400 uppercase text-[10px]">
                      <th className="py-2.5 px-3">ID</th>
                      <th className="py-2.5 px-3">Format</th>
                      <th className="py-2.5 px-3">Scope</th>
                      <th className="py-2.5 px-3">Docs / Records</th>
                      <th className="py-2.5 px-3">Status</th>
                      <th className="py-2.5 px-3">Filename</th>
                      <th className="py-2.5 px-3">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {exportHistory.map((item) => (
                      <tr key={item.id} className="bg-surface-950/30">
                        <td className="py-2.5 px-3 font-mono text-slate-400">#{item.id}</td>
                        <td className="py-2.5 px-3 uppercase font-mono text-brand-300">{item.export_format}</td>
                        <td className="py-2.5 px-3 capitalize text-slate-200">{item.export_scope}</td>
                        <td className="py-2.5 px-3 font-mono text-white">
                          {item.exported_documents}/{item.requested_documents} docs • {item.exported_records} rec
                        </td>
                        <td className="py-2.5 px-3">
                          <Badge
                            variant={
                              item.status === 'completed'
                                ? 'success'
                                : item.status === 'failed'
                                ? 'danger'
                                : 'warning'
                            }
                            size="xs"
                          >
                            {item.status}
                          </Badge>
                        </td>
                        <td className="py-2.5 px-3 font-mono text-[11px] text-slate-400 truncate max-w-[200px]">
                          {item.download_filename || item.failure_reason || 'N/A'}
                        </td>
                        <td className="py-2.5 px-3 text-slate-400 whitespace-nowrap">
                          {item.created_at ? new Date(item.created_at).toLocaleString() : ''}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

