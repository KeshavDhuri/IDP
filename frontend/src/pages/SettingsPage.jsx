import React, { useState, useEffect } from 'react';
import {
  Database,
  HardDrive,
  Cpu,
  User,
  Shield,
  RefreshCw,
  FileSearch,
  Layers,
  GitBranch,
  CheckCircle2,
} from 'lucide-react';
import { systemApi } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { SkeletonCard } from '../components/ui/Skeleton';

export function SettingsPage() {
  const { user } = useAuth();
  const [systemStatus, setSystemStatus] = useState(null);
  const [isLoading, setIsLoading] = useState(true);

  const fetchStatus = async () => {
    try {
      setIsLoading(true);
      const data = await systemApi.getStatus();
      setSystemStatus(data);
    } catch (err) {
      console.error('Failed to load system status:', err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchStatus();
  }, []);

  const aiEnabled = Boolean(systemStatus?.ai?.enabled);
  const aiAvailable = Boolean(systemStatus?.ai?.provider_available);

  const capabilities = [
    {
      title: 'Native PDF Extraction',
      detail: 'Direct text stream extraction via PyMuPDF',
      status: 'Active',
      variant: 'success',
      icon: FileSearch,
    },
    {
      title: 'Optical Character Recognition',
      detail: `Scanned PDF and image fallback via ${(systemStatus?.processing?.ocr_engine || 'Tesseract').toUpperCase()}`,
      status: 'Active',
      variant: 'success',
      icon: Cpu,
    },
    {
      title: 'Category Extraction & Validation',
      detail: `Threshold ${systemStatus?.processing?.confidence_threshold ? `${Math.round(systemStatus.processing.confidence_threshold * 100)}%` : '70%'} with PII masking`,
      status: 'Enforced',
      variant: 'info',
      icon: Layers,
    },
    {
      title: 'Optional AI Recovery',
      detail: aiEnabled
        ? `Provider ${systemStatus?.ai?.provider || 'configured'} (${aiAvailable ? 'available' : 'unavailable'})`
        : 'Disabled by local privacy default (deterministic mode)',
      status: aiEnabled && aiAvailable ? 'Enabled' : 'Deterministic',
      variant: aiEnabled && aiAvailable ? 'success' : 'default',
      icon: GitBranch,
    },
  ];

  return (
    <div className="max-w-5xl mx-auto space-y-5">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3 pb-4 border-b border-edge">
        <div>
          <h1 className="font-serif text-2xl sm:text-3xl font-bold text-ink tracking-tight">
            System &amp; Diagnostics
          </h1>
          <p className="text-xs text-ink-muted mt-1">
            Active account session, database health, storage limits, and processing engine capabilities
          </p>
        </div>
        <Button
          size="sm"
          variant="outline"
          onClick={fetchStatus}
          isLoading={isLoading}
          leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
        >
          Refresh Status
        </Button>
      </div>

      {isLoading && !systemStatus ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* User Account */}
            <section className="bg-panel border border-edge rounded-lg overflow-hidden">
              <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <User className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
                  <h2 className="text-sm font-semibold text-ink">User Account</h2>
                </div>
                <Badge variant="success" size="xs">Active Session</Badge>
              </div>
              <div className="px-4 py-1 text-xs divide-y divide-edge">
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Full Name</span>
                  <span className="font-semibold text-ink">{user?.full_name || 'N/A'}</span>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Email Address</span>
                  <span className="font-mono text-ink-secondary">{user?.email || 'N/A'}</span>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Account ID</span>
                  <span className="font-mono text-ink tabular-nums">#{user?.id || 'N/A'}</span>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Session Security</span>
                  <span className="text-status-success font-medium inline-flex items-center gap-1">
                    <Shield className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Authenticated Session</span>
                  </span>
                </div>
              </div>
            </section>

            {/* Database Health */}
            <section className="bg-panel border border-edge rounded-lg overflow-hidden">
              <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Database className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
                  <h2 className="text-sm font-semibold text-ink">Database</h2>
                </div>
                <Badge variant={systemStatus?.database?.connected ? 'success' : 'danger'} size="xs" dot>
                  {systemStatus?.database?.connected ? 'Connected' : 'Offline'}
                </Badge>
              </div>
              <div className="px-4 py-1 text-xs divide-y divide-edge">
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Server Endpoint</span>
                  <span className="font-mono text-ink tabular-nums">
                    {systemStatus?.database?.host || 'localhost'}:{systemStatus?.database?.port || '3306'}
                  </span>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Database Engine</span>
                  <span className="font-mono text-ink-secondary">MySQL 8.0</span>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Schema Name</span>
                  <span className="font-mono text-status-success font-medium">
                    {systemStatus?.database?.database_name || 'idp_db'}
                  </span>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Schema Status</span>
                  <span className="font-mono text-accent-secondary">Active Migrations</span>
                </div>
              </div>
            </section>

            {/* Storage System */}
            <section className="bg-panel border border-edge rounded-lg overflow-hidden">
              <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <HardDrive className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
                  <h2 className="text-sm font-semibold text-ink">Document Storage</h2>
                </div>
                <Badge variant="default" size="xs">Local Vault</Badge>
              </div>
              <div className="px-4 py-1 text-xs divide-y divide-edge">
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Uploads Directory</span>
                  <span
                    className="font-mono text-xs text-ink-secondary truncate max-w-[220px]"
                    title={systemStatus?.storage?.storage_directory}
                  >
                    {systemStatus?.storage?.storage_directory || 'storage/uploads'}
                  </span>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Max Upload Limit</span>
                  <span className="font-mono text-ink tabular-nums font-semibold">
                    {systemStatus?.storage?.max_upload_size_mb || 25} MB
                  </span>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Accepted Formats</span>
                  <span className="font-mono text-ink-secondary">PDF, PNG, JPEG</span>
                </div>
              </div>
            </section>

            {/* Processing & OCR Engine */}
            <section className="bg-panel border border-edge rounded-lg overflow-hidden">
              <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Cpu className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
                  <h2 className="text-sm font-semibold text-ink">Processing &amp; OCR Engine</h2>
                </div>
                <Badge variant={aiEnabled && aiAvailable ? 'info' : 'default'} size="xs">
                  {aiEnabled && aiAvailable ? 'Hybrid Ready' : 'Deterministic'}
                </Badge>
              </div>
              <div className="px-4 py-1 text-xs divide-y divide-edge">
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Primary PDF Extractor</span>
                  <span className="font-mono text-accent-secondary">PyMuPDF</span>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">OCR Engine</span>
                  <span className="font-mono text-ink">
                    {systemStatus?.processing?.ocr_engine?.toUpperCase() || 'TESSERACT'}
                  </span>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">Confidence Threshold</span>
                  <span className="font-mono tabular-nums text-status-success font-semibold">
                    {systemStatus?.processing?.confidence_threshold
                      ? `${Math.round(systemStatus.processing.confidence_threshold * 100)}%`
                      : '70%'}
                  </span>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <span className="text-ink-muted">AI Provider</span>
                  <span className="font-mono text-ink-secondary">
                    {aiEnabled ? `${systemStatus?.ai?.provider || 'configured'}` : 'Disabled'}
                  </span>
                </div>
              </div>
            </section>
          </div>

          {/* Pipeline Capabilities Ledger */}
          <section className="bg-panel border border-edge rounded-lg overflow-hidden">
            <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
                <h2 className="text-sm font-semibold text-ink">Pipeline Capabilities</h2>
              </div>
              <span className="text-xs text-ink-muted font-mono">Local-first configuration</span>
            </div>
            <div className="divide-y divide-edge">
              {capabilities.map((cap) => {
                const Icon = cap.icon;
                return (
                  <div
                    key={cap.title}
                    className="px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                  >
                    <div className="flex items-start gap-2.5 min-w-0">
                      <Icon className="w-4 h-4 text-accent shrink-0 mt-0.5" aria-hidden="true" />
                      <div>
                        <p className="text-xs font-semibold text-ink">{cap.title}</p>
                        <p className="text-xs text-ink-muted">{cap.detail}</p>
                      </div>
                    </div>
                    <Badge variant={cap.variant} size="xs" className="self-start sm:self-center">
                      {cap.status}
                    </Badge>
                  </div>
                );
              })}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
