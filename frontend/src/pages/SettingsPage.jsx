import React, { useState, useEffect } from 'react';
import {
  Settings2,
  Server,
  Database,
  HardDrive,
  Cpu,
  User,
  Shield,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
} from 'lucide-react';
import { systemApi } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';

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

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg sm:text-xl font-bold text-white tracking-tight">System & Diagnostics</h2>
          <p className="text-xs text-slate-400">
            Real-time backend configuration, MySQL database engine, and storage telemetry.
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={fetchStatus} isLoading={isLoading} leftIcon={<RefreshCw className="w-3.5 h-3.5" />}>
          Refresh Telemetry
        </Button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* User Profile Card */}
        <Card className="space-y-4">
          <CardHeader className="p-0 pb-3 border-b border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <User className="w-4 h-4 text-brand-400" />
              <CardTitle>User Account</CardTitle>
            </div>
            <Badge variant="brand" size="xs">Active Session</Badge>
          </CardHeader>
          <div className="space-y-3 text-xs">
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Full Name:</span>
              <span className="font-semibold text-white">{user?.full_name || 'N/A'}</span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Email Address:</span>
              <span className="font-mono text-slate-200">{user?.email || 'N/A'}</span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Account ID:</span>
              <span className="font-mono text-slate-200">#{user?.id || 'N/A'}</span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-slate-400">Security Model:</span>
              <span className="text-emerald-400 font-medium flex items-center gap-1">
                <Shield className="w-3 h-3" /> HS256 JWT Bearer
              </span>
            </div>
          </div>
        </Card>

        {/* Database Engine Card */}
        <Card className="space-y-4">
          <CardHeader className="p-0 pb-3 border-b border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Database className="w-4 h-4 text-emerald-400" />
              <CardTitle>MySQL Database</CardTitle>
            </div>
            <Badge variant={systemStatus?.database?.connected ? 'success' : 'danger'} size="xs" dot>
              {systemStatus?.database?.connected ? 'Connected' : 'Offline'}
            </Badge>
          </CardHeader>
          <div className="space-y-3 text-xs">
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Host / Engine:</span>
              <span className="font-mono text-slate-200">
                {systemStatus?.database?.host || 'localhost'}:{systemStatus?.database?.port || '3306'} (MySQL 8.0)
              </span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Database Name:</span>
              <span className="font-mono text-emerald-300">
                {systemStatus?.database?.database_name || 'idp_db'}
              </span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">ORM Layer:</span>
              <span className="font-mono text-slate-200">SQLAlchemy 2.0 (PyMySQL)</span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-slate-400">Schema Governance:</span>
              <span className="text-brand-300 font-mono">Alembic Managed (MySQL 8.0)</span>
            </div>
          </div>
        </Card>

        {/* Storage Engine Card */}
        <Card className="space-y-4">
          <CardHeader className="p-0 pb-3 border-b border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <HardDrive className="w-4 h-4 text-purple-400" />
              <CardTitle>Storage System</CardTitle>
            </div>
            <Badge variant="purple" size="xs">Local Disk Pool</Badge>
          </CardHeader>
          <div className="space-y-3 text-xs">
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Uploads Directory:</span>
              <span className="font-mono text-[11px] text-slate-300 truncate max-w-[200px]" title={systemStatus?.storage?.storage_directory}>
                {systemStatus?.storage?.storage_directory || 'storage/uploads'}
              </span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Max Upload Limit:</span>
              <span className="font-mono text-white">
                {systemStatus?.storage?.max_upload_size_mb || 25} MB
              </span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-slate-400">MIME Whitelist:</span>
              <span className="font-mono text-slate-300">PDF, PNG, JPEG</span>
            </div>
          </div>
        </Card>

        {/* Processing Configuration Card */}
        <Card className="space-y-4">
          <CardHeader className="p-0 pb-3 border-b border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Cpu className="w-4 h-4 text-amber-400" />
              <CardTitle>Processing & OCR Engine</CardTitle>
            </div>
            <Badge variant="warning" size="xs">Deterministic</Badge>
          </CardHeader>
          <div className="space-y-3 text-xs">
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Primary PDF Extractor:</span>
              <span className="font-mono text-brand-300">PyMuPDF (fitz)</span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">OCR Engine:</span>
              <span className="font-mono text-slate-200">
                {systemStatus?.processing?.ocr_engine?.toUpperCase() || 'TESSERACT'}
              </span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-slate-400">Confidence Threshold:</span>
              <span className="font-mono text-emerald-400 font-semibold">
                {systemStatus?.processing?.confidence_threshold
                  ? `${Math.round(systemStatus.processing.confidence_threshold * 100)}%`
                  : '70%'}
              </span>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
