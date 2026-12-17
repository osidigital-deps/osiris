/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Plus } from "lucide-react";

export function TemplatePreview({ templateKey }: { templateKey: string }) {
  switch (templateKey) {
    case "blank":
      return (
        <div className="flex h-full w-full items-center justify-center bg-surface-1">
          <div className="flex size-9 items-center justify-center rounded-full border border-dashed border-strong bg-surface-2 text-secondary transition-transform group-hover:scale-110">
            <Plus className="size-5" />
          </div>
        </div>
      );
    case "retrospective":
      return (
        <svg viewBox="0 0 180 104" className="h-full w-full" fill="none">
          <rect width="180" height="104" fill="#F8FAFC" />
          <rect x="10" y="16" width="36" height="74" rx="4" fill="#F0FDF4" stroke="#86EFAC" />
          <rect x="52" y="16" width="36" height="74" rx="4" fill="#EFF6FF" stroke="#93C5FD" />
          <rect x="94" y="16" width="36" height="74" rx="4" fill="#FFF1F2" stroke="#FDA4AF" />
          <rect x="136" y="16" width="34" height="74" rx="4" fill="#FEFCE8" stroke="#FDE047" />
          <rect x="14" y="24" width="12" height="12" rx="2" fill="#86EFAC" />
          <rect x="29" y="24" width="12" height="12" rx="2" fill="#BBF7D0" />
          <rect x="14" y="40" width="12" height="12" rx="2" fill="#BBF7D0" />
          <rect x="56" y="24" width="12" height="12" rx="2" fill="#93C5FD" />
          <rect x="71" y="24" width="12" height="12" rx="2" fill="#BAE6FD" />
          <rect x="98" y="24" width="12" height="12" rx="2" fill="#FBCFE8" />
          <rect x="140" y="24" width="26" height="14" rx="2" fill="#FEF08A" />
          <rect x="140" y="42" width="26" height="14" rx="2" fill="#FFFFFF" stroke="#3B82F6" />
        </svg>
      );
    case "flowchart":
      return (
        <svg viewBox="0 0 180 104" className="h-full w-full" fill="none">
          <rect width="180" height="104" fill="#F8FAFC" />
          <rect x="12" y="38" width="34" height="24" rx="12" fill="#EFF6FF" stroke="#3B82F6" strokeWidth="1.5" />
          <rect x="64" y="38" width="34" height="24" rx="5" fill="#EDE9FE" stroke="#8B5CF6" strokeWidth="1.5" />
          <polygon points="126,34 142,50 126,66 110,50" fill="#FEF3C7" stroke="#F59E0B" strokeWidth="1.5" />
          <rect x="150" y="18" width="22" height="20" rx="4" fill="#DCFCE7" stroke="#10B981" strokeWidth="1.5" />
          <rect x="150" y="64" width="22" height="20" rx="4" fill="#FEE2E2" stroke="#EF4444" strokeWidth="1.5" />
          <path
            d="M46 50 H64 M98 50 H110 M142 50 C146 50 146 28 150 28 M126 66 C126 74 140 74 150 74"
            stroke="#64748B"
            strokeWidth="1.5"
          />
        </svg>
      );
    case "roadmap":
      return (
        <svg viewBox="0 0 180 104" className="h-full w-full" fill="none">
          <rect width="180" height="104" fill="#F8FAFC" />
          <rect x="10" y="16" width="50" height="74" rx="4" fill="#ECFDF5" stroke="#6EE7B7" />
          <rect x="65" y="16" width="50" height="74" rx="4" fill="#EFF6FF" stroke="#93C5FD" />
          <rect x="120" y="16" width="50" height="74" rx="4" fill="#F5F3FF" stroke="#C4B5FD" />
          <rect x="15" y="26" width="40" height="18" rx="3" fill="#BBF7D0" />
          <rect x="15" y="49" width="40" height="16" rx="3" fill="#FFFFFF" stroke="#10B981" />
          <rect x="70" y="26" width="40" height="18" rx="3" fill="#BAE6FD" />
          <rect x="125" y="26" width="40" height="18" rx="3" fill="#DDD6FE" />
          <path d="M55 35 H70 M110 35 H125" stroke="#3B82F6" strokeWidth="1.5" />
        </svg>
      );
    case "story-mapping":
      return (
        <svg viewBox="0 0 180 104" className="h-full w-full" fill="none">
          <rect width="180" height="104" fill="#F8FAFC" />
          <rect x="14" y="12" width="44" height="16" rx="4" fill="#EDE9FE" stroke="#8B5CF6" />
          <rect x="68" y="12" width="44" height="16" rx="4" fill="#EFF6FF" stroke="#3B82F6" />
          <rect x="122" y="12" width="44" height="16" rx="4" fill="#DCFCE7" stroke="#10B981" />
          <rect x="10" y="36" width="160" height="28" rx="4" fill="#FEFCE8" stroke="#FDE047" />
          <rect x="10" y="69" width="160" height="25" rx="4" fill="#F1F5F9" stroke="#CBD5E1" />
          <rect x="16" y="42" width="38" height="16" rx="2" fill="#FEF08A" />
          <rect x="70" y="42" width="38" height="16" rx="2" fill="#FED7AA" />
          <rect x="124" y="42" width="38" height="16" rx="2" fill="#BBF7D0" />
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 180 104" className="h-full w-full" fill="none">
          <rect width="180" height="104" fill="#F8FAFC" />
          <rect x="66" y="38" width="48" height="26" rx="13" fill="#EDE9FE" stroke="#7C3AED" strokeWidth="1.5" />
          <rect x="14" y="14" width="32" height="24" rx="3" fill="#FEF08A" />
          <rect x="14" y="64" width="32" height="24" rx="3" fill="#FBCFE8" />
          <rect x="134" y="14" width="32" height="24" rx="3" fill="#BAE6FD" />
          <rect x="134" y="64" width="32" height="24" rx="3" fill="#BBF7D0" />
          <path
            d="M66 47 C54 47 54 26 46 26 M66 55 C54 55 54 76 46 76 M114 47 C126 47 126 26 134 26 M114 55 C126 55 126 76 134 76"
            stroke="#94A3B8"
            strokeWidth="1.5"
          />
        </svg>
      );
  }
}
