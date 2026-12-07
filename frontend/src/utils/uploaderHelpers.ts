import { API_BASE } from "../context/AuthContext";
import { translations } from "../i18n/translations";

export type UploaderStatusGroup = "all" | "verified" | "in_progress" | "attention";

export type UploaderBadgeStatus =
  | "VERIFIED"
  | "AWAITING_VERIFICATION"
  | "OCR_PROCESSING"
  | "FAILED";

export interface DocumentTypeOption {
  id: string;
  label_en: string;
  label_ka: string;
}

export interface UploadConfig {
  max_file_size_bytes: number;
  allowed_extensions: string[];
  min_image_width: number;
  min_image_height: number;
  timezone: string;
  document_types: DocumentTypeOption[];
}

export interface UploaderDocumentItem {
  id: string;
  document_type: string;
  original_filename: string;
  file_size: number;
  lifecycle_status: string;
  badge_status: UploaderBadgeStatus | string;
  status_group: string;
  uploaded_at: string;
  verified_at?: string | null;
  failure_message_en?: string | null;
  failure_message_ka?: string | null;
}

export interface TimelineStep {
  key: string;
  state: "done" | "current" | "pending" | "failed";
  timestamp?: string | null;
}

export interface UploaderDocumentDetail extends UploaderDocumentItem {
  mime_type: string;
  timeline: TimelineStep[];
}

export interface DailyUploadStat {
  date: string;
  day: number;
  label: string;
  count: number;
  is_today: boolean;
}

export interface UploaderAnalyticsData {
  total_uploaded: number;
  uploaded_today: number;
  uploaded_this_week: number;
  uploaded_this_month: number;
  group_counts: {
    all: number;
    verified: number;
    in_progress: number;
    attention: number;
  };
  badge_counts: {
    VERIFIED: number;
    AWAITING_VERIFICATION: number;
    OCR_PROCESSING: number;
    FAILED: number;
  };
  daily_uploads: DailyUploadStat[];
  timezone: string;
}

export const formatFileSize = (bytes: number): string => {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

export const formatDateIST = (
  isoString: string,
  language: "en" | "ka",
  includeYear = false
): string => {
  try {
    const d = new Date(isoString);
    const locale = language === "ka" ? "kn-IN" : "en-GB";
    const datePart = d.toLocaleDateString(locale, {
      timeZone: "Asia/Kolkata",
      day: "numeric",
      month: "short",
      ...(includeYear ? { year: "numeric" } : {}),
    });
    const timePart = d.toLocaleTimeString(language === "ka" ? "kn-IN" : "en-US", {
      timeZone: "Asia/Kolkata",
      hour: "numeric",
      minute: "2-digit",
    });
    return `${datePart}, ${timePart.toLowerCase()}`;
  } catch {
    return isoString;
  }
};

export const formatTodayBannerIST = (language: "en" | "ka"): string => {
  const locale = language === "ka" ? "kn-IN" : "en-GB";
  return new Date().toLocaleDateString(locale, {
    timeZone: "Asia/Kolkata",
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  });
};

export const getGreetingIST = (t: typeof translations.en): string => {
  const hourStr = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Kolkata",
    hour: "numeric",
    hour12: false,
  }).format(new Date());
  const hour = Number.parseInt(hourStr, 10);
  if (hour < 12) return t.greetingMorning;
  if (hour < 17) return t.greetingAfternoon;
  return t.greetingEvening;
};

export const getDocumentTypeDisplay = (
  docType: string,
  t: typeof translations.en,
  language: "en" | "ka" = "en",
  documentTypes: DocumentTypeOption[] = []
): string => {
  const found = documentTypes.find((dt) => dt.id === docType);
  if (found) {
    return language === "ka" ? found.label_ka : found.label_en;
  }
  switch (docType) {
    case "RTC":
      return t.docTypeRTC;
    case "CADASTRAL_MAP":
      return t.docTypeCadastralMap;
    case "AGREEMENT_OF_SALE":
      return t.docTypeAgreementOfSale;
    default:
      return docType;
  }
};

export const getUploaderBadgeInfo = (
  badgeStatus: string,
  t: typeof translations.en
): { label: string; className: string } => {
  switch (badgeStatus) {
    case "VERIFIED":
      return {
        label: t.badgeVERIFIED,
        className: "bg-[#E3F1D6] text-[#1E5410]",
      };
    case "AWAITING_VERIFICATION":
      return {
        label: t.badgeAWAITING_VERIFICATION,
        className: "bg-[#EDE6F7] text-[#4B2E83]",
      };
    case "FAILED":
      return {
        label: t.badgeFAILED,
        className: "bg-[#FBE4E1] text-[#8E1B10]",
      };
    case "OCR_PROCESSING":
    default:
      return {
        label: t.badgeOCR_PROCESSING,
        className: "bg-[#FFF3CD] text-[#7A5200]",
      };
  }
};

export async function downloadOriginalDocument(
  token: string,
  docId: string,
  filename: string
): Promise<void> {
  const res = await fetch(`${API_BASE}/documents/${docId}/file`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) {
    throw new Error("Download failed");
  }
  const blob = await res.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  window.URL.revokeObjectURL(url);
  document.body.removeChild(a);
}
