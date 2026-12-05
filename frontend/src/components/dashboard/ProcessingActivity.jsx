import React from 'react';
import { Link } from 'react-router-dom';
import { Cpu, FileText, GitBranch, Layers, ShieldCheck, Tags } from 'lucide-react';
import { Card } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';

export function ProcessingActivity() {
  const activities = [
    {
      title: 'Native PDF Text Extraction',
      description: 'PyMuPDF rasterless text extraction engine',
      badge: 'Active',
      variant: 'brand',
      icon: FileText,
    },
    {
      title: 'Tesseract OCR Fallback',
      description: 'Multi-page OCR for scanned pages and images',
      badge: 'Integrated',
      variant: 'success',
      icon: Cpu,
    },
    {
      title: 'Document Classification',
      description: 'Rule-based routing with confidence and review flags',
      badge: 'Rule Engine',
      variant: 'info',
      icon: Tags,
    },
    {
      title: 'Workflow Automation & Routing',
      description: 'Queue assignment protecting human-in-the-loop states',
      badge: 'Active',
      variant: 'brand',
      icon: GitBranch,
    },
    {
      title: 'Deterministic Field Parsing',
      description: 'Schema-typed entity and table extraction',
      badge: 'Grounded',
      variant: 'default',
      icon: Layers,
    },
    {
      title: 'Confidence & Range Validation',
      description: 'Threshold enforcement and PII masking on exports',
      badge: 'Enforced',
      variant: 'success',
      icon: ShieldCheck,
    },
  ];

  return (
    <Card className="p-0 overflow-hidden">
      <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-ink">Pipeline Capabilities</h2>
          <p className="text-xs text-ink-muted">Processing stages active on this node</p>
        </div>
        <Link to="/settings">
          <Button size="xs" variant="ghost">Diagnostics</Button>
        </Link>
      </div>
      <div className="divide-y divide-edge">
        {activities.map((act) => {
          const Icon = act.icon;
          return (
            <div
              key={act.title}
              className="px-4 py-2.5 flex items-center justify-between gap-3"
            >
              <div className="flex items-start gap-2.5 min-w-0">
                <Icon className="w-4 h-4 text-accent shrink-0 mt-0.5" aria-hidden="true" />
                <div className="min-w-0">
                  <p className="text-xs font-semibold text-ink leading-tight">{act.title}</p>
                  <p className="text-xs text-ink-muted leading-tight mt-0.5">{act.description}</p>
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
