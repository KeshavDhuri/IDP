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
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { documentsApi } from '../services/api';
import { MetricCard } from '../components/dashboard/MetricCard';
import { RecentDocuments } from '../components/dashboard/RecentDocuments';
import { ProcessingActivity } from '../components/dashboard/ProcessingActivity';
import { UploadDropzone } from '../components/documents/UploadDropzone';
import { Card } from '../components/ui/Card';
import { Button } from '../components/ui/Button';

export function DashboardPage() {
  const { user } = useAuth();
  const [documents, setDocuments] = useState([]);
  const [isLoading, setIsLoading] = useState(true);

  const fetchDocuments = async () => {
    try {
      setIsLoading(true);
      const data = await documentsApi.list({ skip: 0, limit: 10 });
      setDocuments(data.documents || []);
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
  const totalCount = documents.length;
  const completedCount = documents.filter((d) => d.status === 'completed').length;
  const pendingCount = documents.filter((d) => d.status === 'uploaded' || d.status === 'processing').length;
  const failedCount = documents.filter((d) => d.status === 'failed').length;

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
          title="Processed & Ready"
          value={completedCount}
          subtitle="OCR & Text Extracted"
          icon={FileCheck}
          variant="emerald"
        />
        <MetricCard
          title="Pending Pipeline"
          value={pendingCount}
          subtitle="Awaiting text extraction"
          icon={Clock}
          variant="amber"
        />
        <MetricCard
          title="Extraction Engine"
          value="v1.0"
          subtitle="PyMuPDF + Deterministic"
          icon={Zap}
          variant="purple"
        />
      </div>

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
