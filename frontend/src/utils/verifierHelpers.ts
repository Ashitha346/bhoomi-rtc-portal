import { API_BASE } from "../context/AuthContext";
import { translations } from "../i18n/translations";

export interface VerifierQueueItem {
  id: string;
  document_type: string;
  original_filename: string;
  file_size: number;
  uploaded_at: string;
  claimed_at?: string | null;
  assigned_verifier_id?: string | null;
  assigned_verifier_name?: string | null;
  assigned_verifier_employee_id?: string | null;
  claimed_by_me: boolean;
  processing_status: string;
  verification_status: string;
  uploader_name?: string | null;
  uploaded_by_employee_id?: string | null;
  overall_confidence?: number | null;
  needs_review_count: number;
  fields_to_check: number;
}

export interface VerifierAwaitingItem {
  id: string;
  document_type: string;
  original_filename: string;
  uploaded_at: string;
  uploader_name?: string | null;
  uploaded_by_employee_id?: string | null;
  fields_to_check: number;
  overall_confidence?: number | null;
  claimed_by_me: boolean;
}

export interface VerifierAnalyticsData {
  assigned_to_me: number;
  pending_verification: number;
  verified: number;
  needs_correction: number;
  processed_today: number;
  average_verification_time_seconds: number | null;
  average_verification_time_formatted: string | null;
  verified_per_day: Array<{
    date: string;
    day: number;
    label: string;
    count: number;
    is_today: boolean;
  }>;
  status_breakdown: {
    verified?: number;
    in_review?: number;
    sent_back?: number;
  };
  awaiting_review: VerifierAwaitingItem[];
  timezone: string;
}

export interface VerifierHistoryItem {
  document_id: string;
  document_type: string;
  original_filename: string;
  upload_date: string;
  completed_date: string | null;
  verification_status: string;
  processing_status: string;
  history_status: "verified" | "sent_back" | string;
  uploader_name?: string | null;
  uploader_employee_id?: string | null;
  verifier_name?: string | null;
  verifier_employee_id?: string | null;
}

export async function claimAndOpenDocument(
  token: string,
  documentId: string
): Promise<{ ok: true } | { ok: false; conflict: boolean }> {
  const res = await fetch(`${API_BASE}/verification/documents/${documentId}/claim`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (res.ok) {
    return { ok: true };
  }
  if (res.status === 409) {
    return { ok: false, conflict: true };
  }
  return { ok: false, conflict: false };
}

export function getFieldsToCheckBadge(
  count: number,
  t: typeof translations.en
): { label: string; className: string } {
  if (count <= 0) {
    return {
      label: t.badgeNoneFields,
      className: "bg-[#EEF2DD] text-[#2E4A27]",
    };
  }
  const tpl = count === 1 ? t.fieldsSingular : t.fieldsPlural;
  return {
    label: tpl.replace("{n}", String(count)),
    className:
      count >= 3
        ? "bg-[#FBE4E1] text-[#8E1B10]"
        : "bg-[#FFF3CD] text-[#7A5200]",
  };
}
