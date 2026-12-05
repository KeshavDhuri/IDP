import React, { useState, useEffect } from 'react';
import {
  Calendar,
  Download,
  FileSpreadsheet,
  FileText,
  RefreshCw,
  AlertCircle,
  CheckCircle2,
  Tags,
  Cpu,
  AlertTriangle,
} from 'lucide-react';
import { analyticsApi, reportsApi, exportsApi } from '../services/api';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { SkeletonCard } from '../components/ui/Skeleton';
import { MetricCard } from '../components/dashboard/MetricCard';
import { HorizontalBarChart, TrendBarChart } from '../components/analytics/AnalyticsCharts';
import { getCategoryMeta } from '../components/classification/DocumentTypeBadge';
import { WORKFLOW_STATUS_META } from '../components/workflows/WorkflowBadge';
import { useToast } from '../context/ToastContext';
import { extractApiErrorMessage, extractApiErrorMessageAsync } from '../utils/errorMessage';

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
      const msg = extractApiErrorMessage(err, 'Failed to load analytics data.');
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
      const msg = await extractApiErrorMessageAsync(
        err,
        `Failed to export ${format.toUpperCase()} report.`
      );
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
    <div className="space-y-5">
      {/* Header & Date Range Toolbar */}
      <div className="flex flex-col xl:flex-row xl:items-end justify-between gap-4 pb-4 border-b border-edge">
        <div>
          <h1 className="font-serif text-2xl sm:text-3xl font-bold text-ink tracking-tight">
            Analytics &amp; Operational Reports
          </h1>
          <p className="text-xs text-ink-muted mt-1">
            Repository metrics across extraction throughput, classification confidence, queue timing, and human review
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 bg-panel border border-edge-strong/70 rounded-md px-2.5 py-1.5">
            <Calendar className="w-3.5 h-3.5 text-accent shrink-0" aria-hidden="true" />
            <select
              aria-label="Analytics date range"
              value={rangePreset}
              onChange={(e) => setRangePreset(e.target.value)}
              className="bg-transparent text-xs text-ink focus:outline-none"
            >
              {RANGE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value} className="bg-panel text-ink">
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
                className="bg-panel border border-edge-strong/70 rounded-md px-2.5 py-1.5 text-xs text-ink focus:outline-none focus:ring-2 focus:ring-accent-secondary"
              />
              <span className="text-xs text-ink-muted">to</span>
              <input
                type="date"
                aria-label="End date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="bg-panel border border-edge-strong/70 rounded-md px-2.5 py-1.5 text-xs text-ink focus:outline-none focus:ring-2 focus:ring-accent-secondary"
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
            aria-label="Refresh analytics metrics"
            title="Refresh metrics"
          >
            {!isLoading && <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />}
          </Button>
        </div>
      </div>

      {/* Report Export Bar */}
      <section className="bg-panel border border-edge rounded-lg p-4 flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <Download className="w-4 h-4 text-accent shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <h2 className="text-xs font-semibold text-ink">Downloadable Operational Reports</h2>
            <p className="text-xs text-ink-muted">
              Export account-scoped summaries for the active date range without exposing raw document text
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Report type"
            value={reportType}
            onChange={(e) => setReportType(e.target.value)}
            className="bg-panel border border-edge-strong/70 rounded-md px-3 py-1.5 text-xs text-ink focus:outline-none focus:ring-2 focus:ring-accent-secondary"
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
            leftIcon={<FileSpreadsheet className="w-3.5 h-3.5 text-status-success" />}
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
      </section>

      {/* Error State */}
      {errorMessage && (
        <div
          role="alert"
          className="p-3.5 rounded-md bg-status-danger-bg border border-status-danger/30 flex items-center gap-2.5 text-xs text-status-danger"
        >
          <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{errorMessage}</span>
        </div>
      )}

      {isLoading && !overview ? (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : (
        <>
          {/* Integrated 4-Cell KPI Ledger */}
          <section
            aria-label="Analytics key metrics"
            className="bg-panel border border-edge rounded-lg overflow-hidden grid grid-cols-2 lg:grid-cols-4 [&>*]:border-edge [&>*:nth-child(odd)]:border-r lg:[&>*]:border-r lg:[&>*:last-child]:border-r-0 [&>*:nth-child(-n+2)]:border-b lg:[&>*]:border-b-0"
          >
            <MetricCard
              title="Total Documents"
              value={docs?.total_documents ?? 0}
              subtitle={`${docs?.processed_documents ?? 0} processed · ${docs?.failed_documents ?? 0} failed`}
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
              subtitle={`${cls?.high_confidence_count ?? 0} high · ${cls?.low_confidence_count ?? 0} low`}
              icon={Tags}
              variant="purple"
            />
            <MetricCard
              title="Awaiting Human Review"
              value={rev?.documents_awaiting_review ?? 0}
              subtitle={`${rev?.fields_requiring_review ?? 0} fields flagged · ${rev?.fields_edited ?? 0} edited`}
              icon={AlertTriangle}
              variant="amber"
            />
          </section>

          {/* Processing Trends & Extraction Method Breakdown */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            <section className="min-w-0 bg-panel border border-edge rounded-lg p-5 space-y-4 lg:col-span-2">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge pb-3">
                <div>
                  <h2 className="text-sm font-semibold text-ink">
                    Processing &amp; Pipeline Activity Trends
                  </h2>
                  <p className="text-xs text-ink-muted">
                    Daily uploads, processing completions, failures, and completed workflows
                  </p>
                </div>
                <Badge variant="default" size="xs" className="font-mono tabular-nums">
                  {proc?.total_processing_attempts ?? 0} Attempts
                </Badge>
              </div>
              <TrendBarChart
                data={trends}
                series={[
                  { key: 'uploads', label: 'Uploads', color: 'var(--accent-primary)' },
                  { key: 'processing_completed', label: 'Processed', color: 'var(--status-success)' },
                  { key: 'processing_failed', label: 'Failed', color: 'var(--status-danger)' },
                  { key: 'workflows_completed', label: 'Workflows Done', color: 'var(--status-info)' },
                ]}
              />
            </section>

            <section className="min-w-0 bg-panel border border-edge rounded-lg p-5 space-y-4">
              <div className="border-b border-edge pb-3">
                <h2 className="text-sm font-semibold text-ink">OCR vs Native PDF Usage</h2>
                <p className="text-xs text-ink-muted">
                  Extraction method split and mean execution duration
                </p>
              </div>
              <div className="grid grid-cols-2 border-y border-edge divide-x divide-edge bg-subtle">
                <div className="p-2.5">
                  <span className="text-[11px] text-ink-muted block">Native PDF</span>
                  <span className="text-base font-bold font-mono tabular-nums text-ink">
                    {proc?.native_pdf_documents ?? 0}
                  </span>
                </div>
                <div className="p-2.5">
                  <span className="text-[11px] text-ink-muted block">Tesseract OCR</span>
                  <span className="text-base font-bold font-mono tabular-nums text-ink">
                    {proc?.ocr_documents ?? 0}
                  </span>
                </div>
              </div>
              <HorizontalBarChart
                items={methodItems}
                emptyMessage="No extraction records in range."
              />
              <div className="pt-2 border-t border-edge flex justify-between text-xs text-ink-muted">
                <span>Avg Extraction Time</span>
                <span className="font-mono tabular-nums text-ink font-medium">
                  {formatMs(proc?.avg_extraction_time_ms)}
                </span>
              </div>
            </section>
          </div>

          {/* Classification & Workflow Distribution */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <section className="min-w-0 bg-panel border border-edge rounded-lg p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge pb-3">
                <div>
                  <h2 className="text-sm font-semibold text-ink">
                    Classification Category Distribution
                  </h2>
                  <p className="text-xs text-ink-muted">
                    Category volume, confidence, and human overrides
                  </p>
                </div>
                <Badge variant="success" size="xs" className="font-mono tabular-nums">
                  {cls?.human_corrected_count ?? 0} Verified
                </Badge>
              </div>

              <div className="grid grid-cols-3 border-y border-edge divide-x divide-edge bg-subtle">
                <div className="p-2.5">
                  <span className="text-[11px] text-ink-muted block">Classified</span>
                  <span className="text-sm font-bold font-mono tabular-nums text-ink">
                    {cls?.total_classified ?? 0}
                  </span>
                </div>
                <div className="p-2.5">
                  <span className="text-[11px] text-ink-muted block">Needs Review</span>
                  <span className="text-sm font-bold font-mono tabular-nums text-status-warning">
                    {cls?.needs_review_count ?? 0}
                  </span>
                </div>
                <div className="p-2.5">
                  <span className="text-[11px] text-ink-muted block">Overridden</span>
                  <span className="text-sm font-bold font-mono tabular-nums text-status-success">
                    {cls?.overridden_category_count ?? 0}
                  </span>
                </div>
              </div>

              <HorizontalBarChart
                items={classificationItems}
                emptyMessage="No classification records in range."
              />
            </section>

            <section className="min-w-0 bg-panel border border-edge rounded-lg p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge pb-3">
                <div>
                  <h2 className="text-sm font-semibold text-ink">
                    Workflow Status &amp; Queue Workload
                  </h2>
                  <p className="text-xs text-ink-muted">
                    Active queue distribution and workflow lifecycle timing
                  </p>
                </div>
                <Badge variant="info" size="xs" className="font-mono tabular-nums">
                  {wf?.total_in_workflows ?? 0} Routed
                </Badge>
              </div>

              <div className="grid grid-cols-2 border-y border-edge divide-x divide-edge bg-subtle">
                <div className="p-2.5">
                  <span className="text-[11px] text-ink-muted block">Avg Wait in Review</span>
                  <span className="text-sm font-bold font-mono tabular-nums text-ink">
                    {formatDurationSeconds(wf?.avg_time_awaiting_review_seconds)}
                  </span>
                </div>
                <div className="p-2.5">
                  <span className="text-[11px] text-ink-muted block">Avg Completion Time</span>
                  <span className="text-sm font-bold font-mono tabular-nums text-ink">
                    {formatDurationSeconds(wf?.avg_completion_time_seconds)}
                  </span>
                </div>
              </div>

              <HorizontalBarChart
                items={queueItems}
                emptyMessage="No workflow queue assignments in range."
              />

              {workflowStatusItems.length > 0 && (
                <div className="pt-3 border-t border-edge flex flex-wrap gap-2">
                  {workflowStatusItems.map((st) => (
                    <Badge key={st.label} variant="default" size="xs" className="font-mono tabular-nums">
                      {st.label}: {st.value}
                    </Badge>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* Human Review Analytics & Bottlenecks */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <section className="min-w-0 bg-panel border border-edge rounded-lg p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge pb-3">
                <div>
                  <h2 className="text-sm font-semibold text-ink">
                    Human Review Workload
                  </h2>
                  <p className="text-xs text-ink-muted">
                    Field validations, edits, reviewer approvals, and common validation failures
                  </p>
                </div>
                <span className="text-xs font-mono tabular-nums text-ink-muted">
                  Avg review: {formatDurationSeconds(rev?.avg_review_completion_time_seconds)}
                </span>
              </div>

              <div className="grid grid-cols-3 border-y border-edge divide-x divide-edge bg-subtle">
                <div className="p-2.5">
                  <span className="text-[11px] text-ink-muted block">Fields Approved</span>
                  <span className="text-sm font-bold font-mono tabular-nums text-status-success">
                    {rev?.fields_approved ?? 0}
                  </span>
                </div>
                <div className="p-2.5">
                  <span className="text-[11px] text-ink-muted block">Fields Edited</span>
                  <span className="text-sm font-bold font-mono tabular-nums text-purple-700 dark:text-purple-300">
                    {rev?.fields_edited ?? 0}
                  </span>
                </div>
                <div className="p-2.5">
                  <span className="text-[11px] text-ink-muted block">Approved / Rejected</span>
                  <span className="text-sm font-bold font-mono tabular-nums text-ink">
                    {rev?.documents_approved ?? 0} / {rev?.documents_rejected ?? 0}
                  </span>
                </div>
              </div>

              <div className="space-y-2">
                <span className="text-[11px] uppercase tracking-wider font-mono text-ink-muted block">
                  Common Validation Failures
                </span>
                {!rev?.common_validation_failures || rev.common_validation_failures.length === 0 ? (
                  <p className="text-xs text-ink-muted py-3">
                    No validation failures recorded in this period.
                  </p>
                ) : (
                  <div className="divide-y divide-edge border border-edge rounded-md overflow-hidden">
                    {rev.common_validation_failures.map((item, idx) => (
                      <div
                        key={`${item.field_name}-${idx}`}
                        className="p-2.5 bg-canvas flex items-center justify-between gap-2 text-xs min-w-0"
                      >
                        <div className="min-w-0 flex-1">
                          <span className="font-mono font-semibold text-status-warning">
                            {item.field_name}
                          </span>
                          <p className="text-xs text-ink-muted truncate">
                            {item.validation_message}
                          </p>
                        </div>
                        <Badge variant="warning" size="xs" className="font-mono tabular-nums">
                          {item.failure_count}
                        </Badge>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </section>

            <section className="min-w-0 bg-panel border border-edge rounded-lg p-5 space-y-4">
              <div className="border-b border-edge pb-3">
                <h2 className="text-sm font-semibold text-ink">Workflow Queue Bottlenecks</h2>
                <p className="text-xs text-ink-muted">
                  Queues holding pending, awaiting-review, or failed documents
                </p>
              </div>

              {!wf?.bottlenecks || wf.bottlenecks.length === 0 ? (
                <div className="py-10 text-center text-xs text-ink-muted space-y-1">
                  <CheckCircle2 className="w-6 h-6 text-status-success mx-auto" aria-hidden="true" />
                  <p className="font-semibold text-ink">No workflow bottlenecks detected</p>
                  <p>No queues currently have waiting or failed workflows.</p>
                </div>
              ) : (
                <div className="overflow-x-auto border-y border-edge">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-edge bg-subtle text-ink-muted uppercase tracking-wider text-[11px]">
                        <th className="py-2.5 px-3 font-semibold">Queue</th>
                        <th className="py-2.5 px-3 font-semibold text-right">Waiting</th>
                        <th className="py-2.5 px-3 font-semibold text-right">Review</th>
                        <th className="py-2.5 px-3 font-semibold text-right">Failed</th>
                        <th className="py-2.5 px-3 font-semibold text-right">Avg Age</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-edge">
                      {wf.bottlenecks.map((b) => (
                        <tr key={b.queue_name} className="bg-panel">
                          <td className="py-2.5 px-3 font-medium text-ink">{b.queue_name}</td>
                          <td className="py-2.5 px-3 font-mono tabular-nums text-right text-ink">{b.waiting_count}</td>
                          <td className="py-2.5 px-3 font-mono tabular-nums text-right text-status-warning">
                            {b.awaiting_review_count}
                          </td>
                          <td className="py-2.5 px-3 font-mono tabular-nums text-right text-status-danger">
                            {b.failed_count}
                          </td>
                          <td className="py-2.5 px-3 font-mono tabular-nums text-right text-ink-muted">
                            {formatDurationSeconds(b.avg_age_seconds)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </div>

          {/* Structured Data Export Audit History */}
          <section className="min-w-0 bg-panel border border-edge rounded-lg p-4 sm:p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge pb-3">
              <div>
                <h2 className="text-sm font-semibold text-ink">Structured Data Export History</h2>
                <p className="text-xs text-ink-muted">
                  Audit log of recent CSV, JSON, and Excel (.xlsx) extraction exports (no document content stored)
                </p>
              </div>
              <Button
                size="xs"
                variant="outline"
                onClick={loadAnalytics}
                leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
              >
                Refresh
              </Button>
            </div>

            {exportHistory.length === 0 ? (
              <p className="text-xs text-ink-muted py-4 text-center">
                No structured data exports recorded yet. Export documents from the Repository or Document Workspace.
              </p>
            ) : (
              <div className="overflow-x-auto border border-edge rounded-md">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-edge bg-subtle text-ink-muted uppercase tracking-wider text-[11px]">
                      <th className="py-2.5 px-3 font-semibold">ID</th>
                      <th className="py-2.5 px-3 font-semibold">Format</th>
                      <th className="py-2.5 px-3 font-semibold">Scope</th>
                      <th className="py-2.5 px-3 font-semibold">Docs / Records</th>
                      <th className="py-2.5 px-3 font-semibold">Status</th>
                      <th className="py-2.5 px-3 font-semibold">Filename</th>
                      <th className="py-2.5 px-3 font-semibold">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-edge">
                    {exportHistory.map((item) => (
                      <tr key={item.id} className="bg-panel">
                        <td className="py-2.5 px-3 font-mono tabular-nums text-ink-muted">#{item.id}</td>
                        <td className="py-2.5 px-3 uppercase font-mono text-accent-secondary font-medium">
                          {item.export_format}
                        </td>
                        <td className="py-2.5 px-3 capitalize text-ink-secondary">{item.export_scope}</td>
                        <td className="py-2.5 px-3 font-mono tabular-nums text-ink">
                          {item.exported_documents}/{item.requested_documents} docs · {item.exported_records} rec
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
                        <td className="py-2.5 px-3 font-mono text-xs text-ink-muted truncate max-w-[220px]">
                          {item.download_filename || item.failure_reason || 'N/A'}
                        </td>
                        <td className="py-2.5 px-3 font-mono tabular-nums text-ink-muted whitespace-nowrap">
                          {item.created_at ? new Date(item.created_at).toLocaleString() : ''}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

