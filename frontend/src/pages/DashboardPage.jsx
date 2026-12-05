import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  Files,
  FileCheck,
  UploadCloud,
  ArrowRight,
  Tags,
  GitBranch,
  BarChart3,
  ShieldCheck,
  AlertTriangle,
} from 'lucide-react';
import { documentsApi, workflowsApi, analyticsApi, jobsApi } from '../services/api';
import { MetricCard } from '../components/dashboard/MetricCard';
import { RecentDocuments } from '../components/dashboard/RecentDocuments';
import { ProcessingActivity } from '../components/dashboard/ProcessingActivity';
import { UploadDropzone } from '../components/documents/UploadDropzone';
import { getCategoryMeta, DOCUMENT_CATEGORIES } from '../components/classification/DocumentTypeBadge';
import { TrendBarChart } from '../components/analytics/AnalyticsCharts';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { AnimatedList } from '../components/ui/AnimatedList';

export function DashboardPage() {
  const [documents, setDocuments] = useState([]);
  const [totalDocuments, setTotalDocuments] = useState(0);
  const [workflowSummary, setWorkflowSummary] = useState(null);
  const [jobsSummary, setJobsSummary] = useState(null);
  const [analyticsOverview, setAnalyticsOverview] = useState(null);
  const [recentTrends, setRecentTrends] = useState([]);
  const [isLoading, setIsLoading] = useState(true);

  const fetchDocuments = async () => {
    try {
      setIsLoading(true);
      const [docData, wfSummary, ovData, trData, jobsData] = await Promise.all([
        documentsApi.list({ skip: 0, limit: 100 }),
        workflowsApi.getQueues().catch(() => null),
        analyticsApi.getOverview({ range: '30d' }).catch(() => null),
        analyticsApi.getTrends({ range: '30d' }).catch(() => null),
        jobsApi.list({ skip: 0, limit: 10 }).catch(() => null),
      ]);
      setDocuments(docData.documents || []);
      setTotalDocuments(docData.total ?? (docData.documents?.length || 0));
      setWorkflowSummary(wfSummary);
      setJobsSummary(jobsData);
      setAnalyticsOverview(ovData);
      setRecentTrends(trData?.trends || []);
    } catch (err) {
      console.error('Failed to load documents for dashboard:', err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchDocuments();
  }, []);

  const totalCount = totalDocuments;
  const completedCount = documents.filter((d) => d.status === 'completed').length;
  const pendingCount = documents.filter((d) => d.status === 'uploaded' || d.status === 'processing').length;
  const classifiedCount = documents.filter(
    (d) => d.classification_confidence !== null && d.classification_confidence !== undefined
  ).length;
  const reviewNeededCount = documents.filter((d) => d.classification_needs_review).length;
  const categoryBreakdown = DOCUMENT_CATEGORIES.map((cat) => ({
    ...cat,
    count: documents.filter((d) => (d.document_type || 'unknown') === cat.value).length,
  })).filter((item) => item.count > 0);

  const successRate = analyticsOverview?.processing?.success_rate;
  const avgTimeMs = analyticsOverview?.processing?.avg_processing_time_ms;

  return (
    <div className="space-y-5">
      {/* Editorial Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3 pb-4 border-b border-edge">
        <div>
          <h1 className="font-serif text-2xl sm:text-3xl font-bold text-ink tracking-tight">
            Extraction Overview
          </h1>
          <p className="text-xs text-ink-muted mt-1">
            Repository totals, 30-day processing trends, and human review queue distribution
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link to="/documents">
            <Button variant="outline" size="sm" rightIcon={<ArrowRight className="w-3.5 h-3.5" />}>
              Open Repository
            </Button>
          </Link>
          <Link to="/upload">
            <Button variant="primary" size="sm" leftIcon={<UploadCloud className="w-4 h-4" />}>
              Upload Document
            </Button>
          </Link>
        </div>
      </div>

      {/* Integrated 4-Cell KPI Ledger (2x2 on mobile, 4-across on desktop) */}
      <section
        aria-label="Key operational metrics"
        className="bg-panel border border-edge rounded-lg overflow-hidden grid grid-cols-2 lg:grid-cols-4 [&>*]:border-edge [&>*:nth-child(odd)]:border-r lg:[&>*]:border-r lg:[&>*:last-child]:border-r-0 [&>*:nth-child(-n+2)]:border-b lg:[&>*]:border-b-0"
      >
        <MetricCard
          title="Total Documents"
          value={totalCount}
          subtitle="Ingested in repository"
          icon={Files}
          variant="brand"
        />
        <MetricCard
          title="Processing Success"
          value={successRate !== null && successRate !== undefined ? `${successRate}%` : completedCount}
          subtitle={
            avgTimeMs !== null && avgTimeMs !== undefined
              ? `Avg ${avgTimeMs} ms latency`
              : 'OCR & text extracted'
          }
          icon={FileCheck}
          variant="emerald"
        />
        <MetricCard
          title="Awaiting Review"
          value={analyticsOverview?.reviews?.documents_awaiting_review ?? pendingCount}
          subtitle={`${analyticsOverview?.reviews?.fields_requiring_review ?? 0} fields flagged`}
          icon={ShieldCheck}
          variant="amber"
        />
        <MetricCard
          title="Classified Docs"
          value={analyticsOverview?.classification?.total_classified ?? classifiedCount}
          subtitle={
            reviewNeededCount > 0
              ? `${reviewNeededCount} low-confidence review`
              : `${completedCount} OCR processed`
          }
          icon={Tags}
          variant="purple"
        />
      </section>

      {/* Processing Trends + Review & Queue Workload */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <Card className="p-0 overflow-hidden lg:col-span-2 flex flex-col">
          <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <BarChart3 className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
              <div>
                <h2 className="text-sm font-semibold text-ink">Recent Processing Trends (30d)</h2>
                <p className="text-xs text-ink-muted">Daily uploads, completions, and failures</p>
              </div>
            </div>
            <Link to="/analytics">
              <Button size="xs" variant="outline" rightIcon={<ArrowRight className="w-3.5 h-3.5" />}>
                Full Analytics
              </Button>
            </Link>
          </div>

          <div className="p-4 flex-1">
            <TrendBarChart
              data={recentTrends}
              series={[
                { key: 'uploads', label: 'Uploads', color: 'var(--accent-primary)' },
                { key: 'processing_completed', label: 'Completed', color: 'var(--status-success)' },
                { key: 'processing_failed', label: 'Failed', color: 'var(--status-danger)' },
              ]}
            />
          </div>

          {/* Pipeline Job Status Strip */}
          <div className="px-4 py-2.5 border-t border-edge bg-subtle flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-3 font-mono tabular-nums">
              <span className="font-sans text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                Pipeline Jobs:
              </span>
              <span className="text-ink-secondary">
                Queued <strong className="text-ink">{jobsSummary?.status_counts?.queued ?? 0}</strong>
              </span>
              <span className="text-status-info">
                Running <strong>{jobsSummary?.status_counts?.running ?? 0}</strong>
              </span>
              <span className="text-status-warning">
                Retrying <strong>{jobsSummary?.status_counts?.retry_scheduled ?? 0}</strong>
              </span>
              <span className="text-status-success">
                Succeeded <strong>{jobsSummary?.status_counts?.succeeded ?? 0}</strong>
              </span>
              <span className="text-status-danger">
                Failed <strong>{jobsSummary?.status_counts?.failed ?? 0}</strong>
              </span>
            </div>
            <Link to="/processing">
              <Button size="xs" variant="ghost" rightIcon={<ArrowRight className="w-3.5 h-3.5" />}>
                View Queue
              </Button>
            </Link>
          </div>
        </Card>

        {/* Review & Queue Workload */}
        <Card className="p-0 overflow-hidden flex flex-col">
          <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <GitBranch className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
              <div>
                <h2 className="text-sm font-semibold text-ink">Review &amp; Queue Workload</h2>
                <p className="text-xs text-ink-muted">
                  Workflows: <span className="font-mono tabular-nums">{workflowSummary?.total_workflows ?? 0}</span> routed
                </p>
              </div>
            </div>
            <Link to="/processing">
              <Button size="xs" variant="outline">Queues</Button>
            </Link>
          </div>

          {/* Workflow Summary Row */}
          <div className="grid grid-cols-4 divide-x divide-edge border-b border-edge text-center">
            <div className="py-2.5 px-2">
              <span className="text-[11px] text-ink-muted block">Pending</span>
              <span className="text-sm font-bold font-mono tabular-nums text-ink">
                {workflowSummary?.status_counts?.pending ?? 0}
              </span>
            </div>
            <div className="py-2.5 px-2">
              <span className="text-[11px] text-status-warning block">Review</span>
              <span className="text-sm font-bold font-mono tabular-nums text-status-warning">
                {workflowSummary?.status_counts?.awaiting_review ?? 0}
              </span>
            </div>
            <div className="py-2.5 px-2">
              <span className="text-[11px] text-status-success block">Approved</span>
              <span className="text-sm font-bold font-mono tabular-nums text-status-success">
                {analyticsOverview?.reviews?.documents_approved ?? 0}
              </span>
            </div>
            <div className="py-2.5 px-2">
              <span className="text-[11px] text-status-danger block">Failed</span>
              <span className="text-sm font-bold font-mono tabular-nums text-status-danger">
                {workflowSummary?.status_counts?.failed ?? 0}
              </span>
            </div>
          </div>

          {/* Active Queues List */}
          <div className="flex-1">
            {!workflowSummary || !workflowSummary.queues || workflowSummary.queues.length === 0 ? (
              <div className="p-6 text-center text-xs text-ink-muted">
                No documents routed into active queues yet.
              </div>
            ) : (
              <AnimatedList
                items={workflowSummary.queues.slice(0, 6)}
                keyExtractor={(q) => q.queue_name}
                renderItem={(q) => (
                  <Link
                    to={`/documents?assigned_queue=${encodeURIComponent(q.queue_name)}`}
                    className="px-4 py-2.5 flex items-center justify-between gap-2 text-xs hover:bg-subtle transition-colors duration-150"
                  >
                    <span className="font-medium text-ink truncate">{q.queue_name}</span>
                    <Badge variant={q.queue_name.includes('Review') || q.queue_name.includes('Verification') ? 'warning' : 'default'} size="xs">
                      <span className="font-mono tabular-nums">{q.count}</span>
                    </Badge>
                  </Link>
                )}
              />
            )}
          </div>
        </Card>
      </div>

      {/* Classification Breakdown + Quick Upload */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
        <Card className="p-4 lg:col-span-2 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-ink">Classification Distribution</h2>
              <p className="text-xs text-ink-muted">Categorized documents across active repository</p>
            </div>
            {reviewNeededCount > 0 && (
              <Badge variant="warning" size="xs">
                <AlertTriangle className="w-3 h-3 shrink-0" aria-hidden="true" />
                <span>{reviewNeededCount} Low-Confidence Review</span>
              </Badge>
            )}
          </div>
          {categoryBreakdown.length === 0 ? (
            <p className="text-xs text-ink-muted">No documents ingested yet.</p>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              {categoryBreakdown.map((cat) => {
                const meta = getCategoryMeta(cat.value);
                return (
                  <Link
                    key={cat.value}
                    to={`/documents?document_type=${encodeURIComponent(cat.value)}`}
                    className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-md border border-edge bg-subtle hover:bg-hover text-xs transition-colors duration-150"
                  >
                    <span className="font-medium text-ink-secondary">{meta.label}</span>
                    <span className="font-mono tabular-nums font-semibold text-ink">{cat.count}</span>
                  </Link>
                );
              })}
            </div>
          )}
        </Card>

        <Card className="p-4 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-ink">Quick Upload</h2>
            <span className="text-xs text-ink-muted">PDF, PNG, JPEG</span>
          </div>
          <UploadDropzone compact onUploadSuccess={() => fetchDocuments()} />
        </Card>
      </div>

      {/* Bottom Operational Table & Node Capabilities */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
        <div className="lg:col-span-2">
          <RecentDocuments documents={documents} isLoading={isLoading} />
        </div>
        <div className="lg:col-span-1">
          <ProcessingActivity />
        </div>
      </div>
    </div>
  );
}
