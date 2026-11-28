import React from 'react';
import { Menu, Search, UploadCloud, CheckCircle2, AlertCircle } from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';
import { Button } from '../ui/Button';

export function Topbar({ onOpenSidebar, backendHealthy }) {
  const location = useLocation();

  // Determine title from route
  const getPageTitle = (path) => {
    if (path === '/' || path === '/dashboard') return { title: 'Dashboard', subtitle: 'Overview & Document Metrics' };
    if (path.startsWith('/documents')) return { title: 'Document Repository', subtitle: 'Manage, inspect, and extract document files' };
    if (path === '/upload') return { title: 'Upload Documents', subtitle: 'Ingest PDF, PNG, and JPEG files for processing' };
    if (path === '/processing') return { title: 'Processing & Review Queue', subtitle: 'Real-time text extraction and workflow routing' };
    if (path === '/analytics') return { title: 'Analytics & Reporting', subtitle: 'Operational metrics, trends, and CSV/PDF exports' };
    if (path.startsWith('/extraction')) return { title: 'Extraction & Review', subtitle: 'Structured intelligence and field validation' };
    if (path === '/settings') return { title: 'System & Diagnostics', subtitle: 'Server environment, MySQL database, and storage' };
    return { title: 'Workspace', subtitle: 'IDP Platform' };
  };

  const { title, subtitle } = getPageTitle(location.pathname);

  return (
    <header className="h-16 px-4 lg:px-8 border-b border-slate-800/80 bg-surface-900/80 backdrop-blur-md flex items-center justify-between sticky top-0 z-30">
      {/* Left: Mobile Toggle & Page Title */}
      <div className="flex items-center gap-3">
        <button
          onClick={onOpenSidebar}
          className="p-2 text-slate-400 hover:text-white rounded-lg hover:bg-surface-800 lg:hidden"
        >
          <Menu className="w-5 h-5" />
        </button>
        <div>
          <h1 className="text-sm lg:text-base font-bold text-white tracking-tight leading-tight">
            {title}
          </h1>
          <p className="text-[11px] text-slate-400 hidden sm:block">{subtitle}</p>
        </div>
      </div>

      {/* Right: Quick Search, Status, Upload Action */}
      <div className="flex items-center gap-3">
        {/* Backend Status indicator */}
        <div className="hidden md:flex items-center gap-1.5 px-2.5 py-1 bg-surface-950/60 border border-slate-800 rounded-full text-xs">
          {backendHealthy ? (
            <>
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <span className="text-emerald-300 font-medium">Backend Ready</span>
            </>
          ) : (
            <>
              <AlertCircle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
              <span className="text-amber-300 font-medium">Connecting...</span>
            </>
          )}
        </div>

        {/* Quick Upload CTA */}
        {location.pathname !== '/upload' && (
          <Link to="/upload">
            <Button size="sm" variant="primary" leftIcon={<UploadCloud className="w-3.5 h-3.5" />}>
              <span className="hidden sm:inline">Upload</span>
            </Button>
          </Link>
        )}
      </div>
    </header>
  );
}
