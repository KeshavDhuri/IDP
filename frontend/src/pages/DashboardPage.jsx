import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  Files,
  FileCheck,
  Clock,
  Zap,
  UploadCloud,
  ArrowRight,
  Sparkles,
  Server,
  Database,
  Layers,
  AlertTriangle,
  Tags,
  GitBranch,
  CheckCircle2,
  XCircle,
  BarChart3,
  ShieldCheck,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { documentsApi, workflowsApi, analyticsApi, jobsApi } from '../services/api';
import { MetricCard } from '../components/dashboard/MetricCard';
import { RecentDocuments } from '../components/dashboard/RecentDocuments';
import { ProcessingActivity } from '../components/dashboard/ProcessingActivity';
import { UploadDropzone } from '../components/documents/UploadDropzone';
import { DocumentTypeBadge, DOCUMENT_CATEGORIES } from '../components/classification/DocumentTypeBadge';
import { WorkflowQueueBadge } from '../components/workflows/WorkflowBadge';
import { TrendBarChart } from '../components/analytics/AnalyticsCharts';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';

export function DashboardPage() {
  const { user } = useAuth();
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

  // Compute metrics from actual data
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

  return (
    <div className="space-y-6">
      {/* Welcome Hero Banner */}
      <div className="p-6 rounded-2xl bg-gradient-to-r from-surface-900 via-surface-850 to-surface-900 border border-slate-800 flex flex-col md:flex-row items-start md:items-center justify-between gap-4 shadow-sm">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <span className="text-xs bg-brand-500/10 text-brand-300 font-semibold px-2.5 py-0.5 rounded-full border border-brand-500/30 flex items-center gap-1.5">
              <Sparkles className="w-3 h-3 text-brand-400" />
              IDP Engine Online
            </span>
          </div>
          <h2 className="text-lg sm:text-xl font-bold text-white tracking-tight">
            Welcome back, {user?.full_name || 'Document Specialist'}
          </h2>
          <p className="text-xs text-slate-400 max-w-xl">
            High-throughput deterministic document extraction, OCR fallback, and structured field intelligence.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <Link to="/upload">
            <Button variant="primary" size="sm" leftIcon={<UploadCloud className="w-4 h-4" />}>
              Upload Document
            </Button>
          </Link>
          <Link to="/documents">
            <Button variant="outline" size="sm" rightIcon={<ArrowRight className="w-4 h-4" />}>
              View All Files
            </Button>
          </Link>
        </div>
      </div>

      {/* KPI Metrics Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Total Documents"
          value={totalCount}
          subtitle="Ingested in repository"
          icon={Files}
          variant="brand"
        />
        <MetricCard
          title="Processing Success"
          value={
            analyticsOverview?.processing?.success_rate !== null &&
            analyticsOverview?.processing?.success_rate !== undefined
              ? `${analyticsOverview.processing.success_rate}%`
              : `${completedCount}`
          }
          subtitle={
            analyticsOverview?.processing?.avg_processing_time_ms !== null &&
            analyticsOverview?.processing?.avg_processing_time_ms !== undefined
              ? `Avg ${analyticsOverview.processing.avg_processing_time_ms} ms`
              : 'OCR & Text Extracted'
          }
          icon={FileCheck}
          variant="emerald"
        />
        <MetricCard
          title="Human Review Load"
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
              ? `${reviewNeededCount} flagged for review`
              : `${completedCount} OCR processed`
          }
          icon={Tags}
          variant="purple"
        />
      </div>

      {/* Recent Processing Trends & Review Snapshot */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="p-4 space-y-3 lg:col-span-2">
          <div className="flex items-center justify-between">
            <div>
              <div className="flex items-center gap-2">
                <BarChart3 className="w-4 h-4 text-brand-400" />
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                  Recent Processing Trends (30d)
                </h3>
              </div>
              <p className="text-[11px] text-slate-400 mt-0.5">
                Daily processing completions vs failures across your document pipeline
              </p>
            </div>
            <Link to="/analytics">
              <Button size="xs" variant="outline" rightIcon={<ArrowRight className="w-3.5 h-3.5" />}>
                Full Analytics
              </Button>
            </Link>
          </div>
          <TrendBarChart
            data={recentTrends}
            series={[
              { key: 'uploads', label: 'Uploads', color: '#6366f1' },
              { key: 'processing_completed', label: 'Completed', color: '#10b981' },
              { key: 'processing_failed', label: 'Failed', color: '#f43f5e' },
            ]}
          />
        </Card>

        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
              Human Review Workload
            </h3>
            <Link to="/analytics">
              <Button size="xs" variant="ghost">Details</Button>
            </Link>
          </div>
          <div className="grid grid-cols-2 gap-2 text-xs">
            <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Docs Awaiting Review</span>
              <span className="text-base font-bold font-mono text-amber-300">
                {analyticsOverview?.reviews?.documents_awaiting_review ?? 0}
              </span>
            </div>
            <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Fields Flagged</span>
              <span className="text-base font-bold font-mono text-white">
                {analyticsOverview?.reviews?.fields_requiring_review ?? 0}
              </span>
            </div>
            <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Docs Approved</span>
              <span className="text-base font-bold font-mono text-emerald-300">
                {analyticsOverview?.reviews?.documents_approved ?? 0}
              </span>
            </div>
            <div className="p-2.5 rounded-lg bg-surface-950/70 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Docs Rejected</span>
              <span className="text-base font-bold font-mono text-rose-300">
                {analyticsOverview?.reviews?.documents_rejected ?? 0}
              </span>
            </div>
          </div>
        </Card>
      </div>

      {/* Workflow Automation & Queue Distribution */}
      <Card className="p-4 space-y-4">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <GitBranch className="w-4 h-4 text-brand-400" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Workflow Automation & Queue Distribution
              </h3>
            </div>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Live routing states and queue workloads across automated document pipelines
            </p>
          </div>
          <Link to="/processing">
            <Button size="xs" variant="outline" rightIcon={<ArrowRight className="w-3.5 h-3.5" />}>
              Open Workflow Queues
            </Button>
          </Link>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          <div className="p-3 rounded-xl bg-surface-950/70 border border-slate-800/80">
            <p className="text-[11px] text-slate-400">In Workflows</p>
            <p className="text-lg font-bold font-mono text-white mt-0.5">
              {workflowSummary?.total_workflows ?? 0}
            </p>
          </div>
          <div className="p-3 rounded-xl bg-surface-950/70 border border-slate-800/80">
            <p className="text-[11px] text-slate-400">Pending</p>
            <p className="text-lg font-bold font-mono text-slate-200 mt-0.5">
              {workflowSummary?.status_counts?.pending ?? 0}
            </p>
          </div>
          <div className="p-3 rounded-xl bg-amber-500/5 border border-amber-500/20">
            <p className="text-[11px] text-amber-300">Awaiting Review</p>
            <p className="text-lg font-bold font-mono text-white mt-0.5">
              {workflowSummary?.status_counts?.awaiting_review ?? 0}
            </p>
          </div>
          <div className="p-3 rounded-xl bg-emerald-500/5 border border-emerald-500/20">
            <p className="text-[11px] text-emerald-300">Completed</p>
            <p className="text-lg font-bold font-mono text-white mt-0.5">
              {workflowSummary?.status_counts?.completed ?? 0}
            </p>
          </div>
          <div className="p-3 rounded-xl bg-rose-500/5 border border-rose-500/20">
            <p className="text-[11px] text-rose-300">Failed</p>
            <p className="text-lg font-bold font-mono text-white mt-0.5">
              {workflowSummary?.status_counts?.failed ?? 0}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-slate-800/60">
          <span className="text-[11px] text-slate-400 mr-1">Active Queues:</span>
          {!workflowSummary || workflowSummary.queues.length === 0 ? (
            <span className="text-xs text-slate-400">No documents routed into queues yet</span>
          ) : (
            workflowSummary.queues.map((q) => (
              <div
                key={q.queue_name}
                className="flex items-center gap-1.5 bg-surface-950/70 border border-slate-800 rounded-lg px-2 py-1"
              >
                <WorkflowQueueBadge queue={q.queue_name} size="xs" />
                <span className="text-xs font-mono font-semibold text-white">{q.count}</span>
              </div>
            ))
          )}
        </div>

        {/* Background Processing Job Summary */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-slate-800/60">
          <div className="flex flex-wrap items-center gap-3 text-[11px]">
            <span className="font-bold uppercase tracking-wider text-slate-400">Pipeline Jobs:</span>
            <span className="font-mono text-slate-300">
              Queued: <strong className="text-white">{jobsSummary?.status_counts?.queued ?? 0}</strong>
            </span>
            <span className="font-mono text-sky-300">
              Running: <strong>{jobsSummary?.status_counts?.running ?? 0}</strong>
            </span>
            <span className="font-mono text-amber-300">
              Retrying: <strong>{jobsSummary?.status_counts?.retry_scheduled ?? 0}</strong>
            </span>
            <span className="font-mono text-emerald-300">
              Succeeded: <strong>{jobsSummary?.status_counts?.succeeded ?? 0}</strong>
            </span>
            <span className="font-mono text-rose-300">
              Failed: <strong>{jobsSummary?.status_counts?.failed ?? 0}</strong>
            </span>
            <span className="font-mono text-slate-400">
              Cancelled: <strong>{jobsSummary?.status_counts?.cancelled ?? 0}</strong>
            </span>
          </div>
          <Link to="/processing">
            <Button size="xs" variant="ghost" rightIcon={<ArrowRight className="w-3.5 h-3.5" />}>
              View Jobs
            </Button>
          </Link>
        </div>
      </Card>

      {/* Classification Routing Summary */}
      <Card className="p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
              Classification & Routing Summary
            </h3>
            {reviewNeededCount > 0 && (
              <Badge variant="warning" size="xs" dot>
                <AlertTriangle className="w-3 h-3" />
                {reviewNeededCount} Low-Confidence Review
              </Badge>
            )}
          </div>
          <p className="text-[11px] text-slate-400">
            Distribution of classified documents across supported categories
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {categoryBreakdown.length === 0 ? (
            <span className="text-xs text-slate-400">No documents ingested yet</span>
          ) : (
            categoryBreakdown.map((cat) => (
              <div
                key={cat.value}
                className="flex items-center gap-1.5 bg-surface-950/70 border border-slate-800 rounded-lg px-2 py-1"
              >
                <DocumentTypeBadge documentType={cat.value} size="xs" />
                <span className="text-xs font-mono font-semibold text-white">{cat.count}</span>
              </div>
            ))
          )}
        </div>
      </Card>

      {/* Quick Upload Section */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
            Fast Document Ingestion
          </h3>
          <span className="text-[11px] text-slate-400">PDF, PNG, JPEG up to 25 MB</span>
        </div>
        <UploadDropzone onUploadSuccess={() => fetchDocuments()} />
      </div>

      {/* Main Bottom Grid: Recent Documents + Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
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
