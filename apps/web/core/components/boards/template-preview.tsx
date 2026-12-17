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
    case "aws-genai-rag":
      return (
        <svg viewBox="0 0 180 104" className="h-full w-full" fill="none">
          <rect width="180" height="104" fill="#F8FAFC" />
          <rect x="8" y="38" width="24" height="22" rx="4" fill="#FFFFFF" stroke="#2563EB" strokeWidth="1.2" />
          <rect x="40" y="14" width="44" height="76" rx="5" fill="#EFF6FF" stroke="#60A5FA" strokeDasharray="3 2" />
          <rect x="46" y="24" width="32" height="18" rx="3" fill="#FFFFFF" stroke="#7C3AED" strokeWidth="1.2" />
          <rect x="46" y="58" width="32" height="18" rx="3" fill="#FFFFFF" stroke="#EA580C" strokeWidth="1.2" />
          <rect x="94" y="14" width="78" height="76" rx="5" fill="#F0FDFA" stroke="#2DD4BF" strokeDasharray="3 2" />
          <rect x="102" y="22" width="62" height="18" rx="3" fill="#FFFFFF" stroke="#0D9488" strokeWidth="1.2" />
          <rect x="102" y="46" width="62" height="16" rx="3" fill="#FFFFFF" stroke="#0D9488" strokeWidth="1.2" />
          <rect x="102" y="68" width="62" height="16" rx="3" fill="#FFFFFF" stroke="#16A34A" strokeWidth="1.2" />
          <path d="M32 49 H46 M78 33 H102 M78 67 H94 V54 H102" stroke="#475569" strokeWidth="1.2" />
        </svg>
      );
    case "microservices-event":
      return (
        <svg viewBox="0 0 180 104" className="h-full w-full" fill="none">
          <rect width="180" height="104" fill="#F8FAFC" />
          <rect x="10" y="40" width="24" height="22" rx="4" fill="#FFFFFF" stroke="#7C3AED" strokeWidth="1.2" />
          <rect x="44" y="14" width="58" height="76" rx="5" fill="#FFF7ED" stroke="#FB923C" strokeDasharray="3 2" />
          <rect x="50" y="22" width="46" height="16" rx="3" fill="#FFFFFF" stroke="#EA580C" strokeWidth="1.2" />
          <rect x="50" y="44" width="46" height="16" rx="3" fill="#FFFFFF" stroke="#4F46E5" strokeWidth="1.2" />
          <rect x="50" y="66" width="46" height="16" rx="3" fill="#FFFFFF" stroke="#D97706" strokeWidth="1.2" />
          <rect x="112" y="14" width="58" height="76" rx="5" fill="#F0FDF4" stroke="#4ADE80" strokeDasharray="3 2" />
          <rect x="118" y="24" width="46" height="16" rx="3" fill="#FFFFFF" stroke="#0F172A" strokeWidth="1.2" />
          <rect x="118" y="48" width="46" height="16" rx="3" fill="#FFFFFF" stroke="#2563EB" strokeWidth="1.2" />
          <rect x="118" y="70" width="46" height="14" rx="3" fill="#FFFFFF" stroke="#DC2626" strokeWidth="1.2" />
          <path d="M34 51 H50 M96 30 H118 M96 52 H118 M96 74 H118" stroke="#64748B" strokeWidth="1.2" />
        </svg>
      );
    case "excalidraw-system-sketch":
      return (
        <svg viewBox="0 0 180 104" className="h-full w-full" fill="none">
          <rect width="180" height="104" fill="#FAF8F5" />
          <path
            d="M16 40 Q32 38 48 41 Q49 52 47 64 Q31 66 15 63 Q14 52 16 40 Z"
            fill="#FFFFFF"
            stroke="#475569"
            strokeWidth="1.4"
          />
          <path
            d="M62 16 Q104 14 142 17 Q144 52 141 88 Q102 90 61 87 Q59 52 62 16 Z"
            fill="#F5F3FF"
            stroke="#8B5CF6"
            strokeWidth="1.3"
            strokeDasharray="4 3"
          />
          <path
            d="M72 28 Q102 26 130 29 Q131 38 129 48 Q101 50 71 47 Z"
            fill="#FFFFFF"
            stroke="#7C3AED"
            strokeWidth="1.4"
          />
          <path
            d="M72 58 Q102 56 130 59 Q131 68 129 78 Q101 80 71 77 Z"
            fill="#FFFFFF"
            stroke="#0D9488"
            strokeWidth="1.4"
          />
          <path
            d="M150 40 Q162 39 172 41 Q173 52 171 64 Q161 65 149 63 Z"
            fill="#FFFFFF"
            stroke="#2563EB"
            strokeWidth="1.4"
          />
          <path
            d="M48 52 Q60 50 72 38 M130 38 Q140 46 150 52 M130 68 Q140 60 150 52"
            stroke="#334155"
            strokeWidth="1.3"
          />
        </svg>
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
