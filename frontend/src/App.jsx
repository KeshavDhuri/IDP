import React, { useState, useEffect } from 'react';
import { FileText, CheckCircle2, Server, Database, Sparkles } from 'lucide-react';

export default function App() {
  const [backendStatus, setBackendStatus] = useState({
    status: 'checking',
    message: 'Connecting to backend...'
  });

  useEffect(() => {
    fetch('http://localhost:8000/health')
      .then(res => res.json())
      .then(data => {
        setBackendStatus({
          status: 'online',
          data: data
        });
      })
      .catch(err => {
        setBackendStatus({
          status: 'offline',
          message: 'Backend not reachable on port 8000 yet (Start backend to connect)'
        });
      });
  }, []);

  return (
    <div className="min-h-screen bg-slate-900 text-slate-100 flex flex-col items-center justify-center p-6">
      <div className="max-w-2xl w-full bg-slate-800/80 border border-slate-700/60 rounded-2xl p-8 backdrop-blur-xl shadow-2xl space-y-6">
        <div className="flex items-center space-x-3">
          <div className="p-3 bg-sky-500/10 border border-sky-500/30 rounded-xl text-sky-400">
            <FileText className="w-8 h-8" />
          </div>
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-white flex items-center gap-2">
              Intelligent Document Processing (IDP)
              <span className="text-xs bg-sky-500/20 text-sky-300 font-medium px-2.5 py-0.5 rounded-full border border-sky-500/30">
                Phase 1 Active
              </span>
            </h1>
            <p className="text-sm text-slate-400">
              AI-Powered Pipeline for Invoices, Resumes, and Receipts
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-2">
          <div className="p-4 bg-slate-800/50 border border-slate-700/50 rounded-xl space-y-1">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-400 uppercase tracking-wider">
              <Server className="w-4 h-4 text-sky-400" /> Backend
            </div>
            <p className="text-sm font-medium text-white">FastAPI 0.115</p>
            <p className="text-xs text-slate-400">Python 3.11</p>
          </div>

          <div className="p-4 bg-slate-800/50 border border-slate-700/50 rounded-xl space-y-1">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-400 uppercase tracking-wider">
              <Database className="w-4 h-4 text-emerald-400" /> Database
            </div>
            <p className="text-sm font-medium text-white">MySQL 8.0</p>
            <p className="text-xs text-slate-400">SQLAlchemy 2.0</p>
          </div>

          <div className="p-4 bg-slate-800/50 border border-slate-700/50 rounded-xl space-y-1">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-400 uppercase tracking-wider">
              <Sparkles className="w-4 h-4 text-amber-400" /> Processing
            </div>
            <p className="text-sm font-medium text-white">PyMuPDF + OCR</p>
            <p className="text-xs text-slate-400">Deterministic + AI</p>
          </div>
        </div>

        <div className="border-t border-slate-700/60 pt-4 flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm">
            <span className="font-medium text-slate-300">Backend Status:</span>
            {backendStatus.status === 'online' ? (
              <span className="flex items-center gap-1.5 text-emerald-400 bg-emerald-500/10 px-2.5 py-1 rounded-full text-xs font-medium border border-emerald-500/20">
                <CheckCircle2 className="w-3.5 h-3.5" /> Healthy ({backendStatus.data?.database})
              </span>
            ) : (
              <span className="text-amber-400 bg-amber-500/10 px-2.5 py-1 rounded-full text-xs font-medium border border-amber-500/20">
                {backendStatus.message}
              </span>
            )}
          </div>
          <span className="text-xs text-slate-400">Environment Ready</span>
        </div>
      </div>
    </div>
  );
}
