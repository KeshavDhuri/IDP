import React from 'react';
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '../ui/Card';
import { Cpu, CheckCircle2, ShieldCheck, Zap, Layers, Sparkles, GitBranch } from 'lucide-react';
import { Badge } from '../ui/Badge';

export function ProcessingActivity({ metrics }) {
  const activities = [
    {
      title: 'Native PDF Text Extraction',
      description: 'High-speed PyMuPDF rasterless text extraction engine',
      badge: 'Active (Fast)',
      variant: 'brand',
      icon: Zap,
    },
    {
      title: 'Tesseract OCR Fallback',
      description: 'Automatic multi-page OCR for scanned pages and images',
      badge: 'Integrated',
      variant: 'emerald',
      icon: Cpu,
    },
    {
      title: 'Intelligent Document Classification',
      description: 'Explainable rule-based routing with confidence & review flags',
      badge: 'Phase 9 Active',
      variant: 'info',
      icon: Sparkles,
    },
    {
      title: 'Workflow Automation & Routing',
      description: 'Priority rule engine assigning queues and HITL review states',
      badge: 'Phase 10 Active',
      variant: 'brand',
      icon: GitBranch,
    },
    {
      title: 'Deterministic Field Parsing',
      description: 'Rule-based contact, education, and skills entity extraction',
      badge: 'Phase 7 Active',
      variant: 'purple',
      icon: Layers,
    },
    {
      title: 'Confidence & Range Validation',
      description: 'Deterministic scoring with human review flag enforcement',
      badge: 'Guaranteed',
      variant: 'success',
      icon: ShieldCheck,
    },
  ];

  return (
    <Card className="space-y-4">
      <CardHeader className="p-0 pb-3">
        <CardTitle>Pipeline Capabilities</CardTitle>
        <CardDescription>Core document processing stages enabled on this node</CardDescription>
      </CardHeader>
      <div className="space-y-3">
        {activities.map((act, index) => {
          const Icon = act.icon;
          return (
            <div
              key={index}
              className="p-3 bg-surface-950/60 border border-slate-800/80 rounded-xl flex items-center justify-between gap-3"
            >
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-lg bg-surface-850 border border-slate-700/60 text-slate-300">
                  <Icon className="w-4 h-4 text-brand-400" />
                </div>
                <div>
                  <h4 className="text-xs font-semibold text-white leading-tight">{act.title}</h4>
                  <p className="text-[11px] text-slate-400 leading-tight mt-0.5">{act.description}</p>
                </div>
              </div>
              <Badge variant={act.variant} size="xs">{act.badge}</Badge>
            </div>
          );
        })}
      </div>
    </Card>
  );
}
