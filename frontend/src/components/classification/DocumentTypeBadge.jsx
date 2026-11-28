import React from 'react';
import {
  FileText,
  Receipt,
  FileSpreadsheet,
  IdCard,
  GraduationCap,
  Landmark,
  Scale,
  HelpCircle,
} from 'lucide-react';
import { Badge } from '../ui/Badge';

export const DOCUMENT_CATEGORIES = [
  { value: 'resume', label: 'Resume / CV', variant: 'brand', icon: FileText },
  { value: 'invoice', label: 'Invoice', variant: 'info', icon: FileSpreadsheet },
  { value: 'receipt', label: 'Receipt', variant: 'purple', icon: Receipt },
  { value: 'identity_document', label: 'Identity Document', variant: 'warning', icon: IdCard },
  { value: 'academic_certificate', label: 'Academic Certificate', variant: 'success', icon: GraduationCap },
  { value: 'bank_statement', label: 'Bank Statement', variant: 'info', icon: Landmark },
  { value: 'legal_document', label: 'Legal Document', variant: 'danger', icon: Scale },
  { value: 'unknown', label: 'Other / Unknown', variant: 'default', icon: HelpCircle },
];

export function getCategoryMeta(documentType) {
  const normalized = (documentType || 'unknown').toLowerCase();
  return (
    DOCUMENT_CATEGORIES.find((cat) => cat.value === normalized) ||
    DOCUMENT_CATEGORIES[DOCUMENT_CATEGORIES.length - 1]
  );
}

export function DocumentTypeBadge({ documentType, size = 'xs', showIcon = true }) {
  const meta = getCategoryMeta(documentType);
  const Icon = meta.icon;

  return (
    <Badge variant={meta.variant} size={size}>
      {showIcon && <Icon className="w-3 h-3 shrink-0" />}
      <span>{meta.label}</span>
    </Badge>
  );
}

