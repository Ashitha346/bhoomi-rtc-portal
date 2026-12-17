import React, { useCallback, useEffect, useState } from "react";
import { API_BASE, useAuth } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import {
  type DocumentTypeOption,
  formatDateIST,
  formatFileSize,
  formatTodayBannerIST,
  getDocumentTypeDisplay,
  getGreetingIST,
} from "../utils/uploaderHelpers";
import { Download, RefreshCw, Search, X } from "lucide-react";

interface AdminEmployeeOption {
  id: string;
  employee_id: string;
  full_name: string;
  role: string;
  status: string;
}

interface AdminUploaderActivity {
  id: string;
  employee_id: string;
  full_name: string;
  status: string;
  total_uploaded: number;
  verified_count: number;
  pending_count: number;
  rejected_count: number;
  last_upload_at: string | null;
}

interface AdminVerifierActivity {
  id: string;
  employee_id: string;
  full_name: string;
  status: string;
  currently_assigned: number;
  verified_count: number;
  sent_back_count: number;
  last_activity_at: string | null;
}

interface AdminOverviewData {
  total_uploaded: number;
  total_processed: number;
  total_verified: number;
  total_pending_verification: number;
  total_rejected: number;
  total_processing: number;
  document_type_counts: Record<string, number>;
  status_counts: Record<string, number>;
  uploader_activity: AdminUploaderActivity[];
  verifier_activity: AdminVerifierActivity[];
  uploaders: AdminEmployeeOption[];
  verifiers: AdminEmployeeOption[];
  timezone: string;
}

interface AdminDocumentItem {
  id: string;
  document_type: string;
  original_filename: string;
  file_size: number;
  processing_status: string;
  verification_status: string;
  admin_status: string;
  uploaded_by_id: string;
  uploader_name: string;
  uploader_employee_id: string;
  uploaded_at: string;
  assigned_verifier_id: string | null;
  assigned_verifier_name: string | null;
  assigned_verifier_employee_id: string | null;
  verifier_name: string | null;
  verifier_employee_id: string | null;
  verified_at: string | null;
  failure_reason: string | null;
}

interface AdminDocumentDetail {
  id: string;
  document_type: string;
  original_filename: string;
  mime_type: string;
  file_size: number;
  processing_status: string;
  verification_status: string;
  admin_status: string;
  uploader_name: string;
  uploader_employee_id: string;
  uploaded_at: string;
  assigned_verifier_name: string | null;
  assigned_verifier_employee_id: string | null;
  claimed_at: string | null;
  verifier_name: string | null;
  verifier_employee_id: string | null;
  verified_at: string | null;
  failure_reason: string | null;
  fields: Array<{
    id: string;
    field_key: string;
    extracted_value: string | null;
    normalized_value: string | null;
    corrected_value: string | null;
    ocr_confidence: number;
    validation_confidence: number;
    requires_human_review: boolean;
    page_number: number;
  }>;
  verification_history: Array<{
    id: string;
    verifier_id: string;
    verifier_name: string;
    verifier_employee_id: string | null;
    field_key: string | null;
    previous_value: string | null;
    new_value: string | null;
    action: string;
    remarks: string | null;
    created_at: string;
  }>;
}

type SortCol = "uploaded_at" | "verified_at" | "filename" | "status";

export const AdminDashboardPage: React.FC = () => {
  const { employee, token } = useAuth();
  const { language, t } = useLanguage();

  const [documentTypes, setDocumentTypes] = useState<DocumentTypeOption[]>([]);
  const [overview, setOverview] = useState<AdminOverviewData | null>(null);
  const [docs, setDocs] = useState<AdminDocumentItem[]>([]);
  const [totalDocs, setTotalDocs] = useState(0);
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [searchText, setSearchText] = useState("");
  const [uploaderFilter, setUploaderFilter] = useState("all");
  const [verifierFilter, setVerifierFilter] = useState("all");
  const [docTypeFilter, setDocTypeFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [sortBy, setSortBy] = useState<SortCol>("uploaded_at");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [detailData, setDetailData] = useState<AdminDocumentDetail | null>(null);
  const [isDetailLoading, setIsDetailLoading] = useState(false);

  useEffect(() => {
    if (!token) return;
    fetch(`${API_BASE}/documents/config`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data?.document_types) {
          setDocumentTypes(data.document_types);
        }
      })
      .catch(() => {});
  }, [token]);

  const fetchAdminData = useCallback(
    async (silent = false) => {
      if (!token) return;
      if (!silent) {
        setIsLoading(true);
      }
      setErrorMsg(null);
      try {
        const params = new URLSearchParams({
          page: String(page),
          page_size: String(pageSize),
          sort_by: sortBy,
          sort_dir: sortDir,
        });
        if (searchText.trim()) params.set("q", searchText.trim());
        if (uploaderFilter !== "all") params.set("uploader", uploaderFilter);
        if (verifierFilter !== "all") params.set("verifier", verifierFilter);
        if (docTypeFilter !== "all") params.set("document_type", docTypeFilter);
        if (statusFilter !== "all") params.set("status", statusFilter);
        if (dateFrom) params.set("date_from", dateFrom);
        if (dateTo) params.set("date_to", dateTo);

        const [ovRes, docsRes] = await Promise.all([
          fetch(`${API_BASE}/admin/overview`, {
            headers: { Authorization: `Bearer ${token}` },
          }),
          fetch(`${API_BASE}/admin/documents?${params.toString()}`, {
            headers: { Authorization: `Bearer ${token}` },
          }),
        ]);

        if (!ovRes.ok || !docsRes.ok) {
          throw new Error(t.adminErrLoad);
        }

        const [ovJson, docsJson] = await Promise.all([ovRes.json(), docsRes.json()]);
        setOverview(ovJson);
        setDocs(docsJson.items || []);
        setTotalDocs(docsJson.total || 0);
      } catch {
        if (!silent) {
          setErrorMsg(t.adminErrLoad);
        }
      } finally {
        if (!silent) {
          setIsLoading(false);
        }
      }
    },
    [
      token,
      page,
      sortBy,
      sortDir,
      searchText,
      uploaderFilter,
      verifierFilter,
      docTypeFilter,
      statusFilter,
      dateFrom,
      dateTo,
      t.adminErrLoad,
    ]
  );

  useEffect(() => {
    fetchAdminData(false);
  }, [fetchAdminData]);

  // Automatic background refresh without full page reload
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        fetchAdminData(true);
      }
    }, 10000);
    return () => window.clearInterval(timer);
  }, [fetchAdminData]);

  useEffect(() => {
    if (!token || !selectedDocId) {
      setDetailData(null);
      return;
    }
    let active = true;
    setIsDetailLoading(true);
    fetch(`${API_BASE}/admin/documents/${selectedDocId}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active) setDetailData(data);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setIsDetailLoading(false);
      });
    return () => {
      active = false;
    };
  }, [token, selectedDocId]);

  const handleDownloadFile = async (docId: string, filename: string) => {
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE}/documents/${docId}/file`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) return;
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch {
      // Ignore transient download error
    }
  };

  const resetFilters = () => {
    setSearchText("");
    setUploaderFilter("all");
    setVerifierFilter("all");
    setDocTypeFilter("all");
    setStatusFilter("all");
    setDateFrom("");
    setDateTo("");
    setPage(1);
  };

  const handleSort = (col: SortCol) => {
    setPage(1);
    if (sortBy === col) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(col);
      setSortDir(col === "filename" ? "asc" : "desc");
    }
  };

  const renderAdminStatusBadge = (adminStatus: string) => {
    const key = adminStatus.toUpperCase();
    if (key === "VERIFIED") {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-[#E3F1D6] text-[#1E5410]">
          {t.adminStatusVerified}
        </span>
      );
    }
    if (key === "REJECTED") {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-[#FBE4E1] text-[#8E1B10]">
          {t.adminStatusRejected}
        </span>
      );
    }
    if (key === "PENDING") {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-[#FFF3CD] text-[#7A5200]">
          {t.adminStatusPending}
        </span>
      );
    }
    if (key === "PROCESSING") {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-[#EEF2DD] text-[#2E4A27]">
          {t.adminStatusProcessing}
        </span>
      );
    }
    return (
      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-[#EDF1E4] text-brand-900">
        {t.adminStatusUploaded}
      </span>
    );
  };

  const totalPages = Math.max(1, Math.ceil(totalDocs / pageSize));
  const fromIdx = totalDocs === 0 ? 0 : (page - 1) * pageSize + 1;
  const toIdx = Math.min(totalDocs, page * pageSize);
  const greeting = getGreetingIST(t);
  const todayBanner = formatTodayBannerIST(language);

  return (
    <div className="max-w-[1240px] mx-auto px-4 sm:px-8 pt-7 pb-14">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-medium text-brand-muted">
            {greeting}, {employee?.full_name || "Administrator"} · {todayBanner}
          </p>
          <h1 className="mt-1 text-[24px] font-semibold tracking-[-0.015em] text-brand-900">
            {t.adminDashTitle}
          </h1>
          <p className="mt-1 text-sm text-brand-muted">{t.adminDashLead}</p>
        </div>

        <button
          type="button"
          onClick={() => fetchAdminData(false)}
          disabled={isLoading}
          className="inline-flex items-center gap-1.5 border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-3.5 py-2 text-[13px] font-medium text-brand-900 transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
          <span>{t.refreshButton}</span>
        </button>
      </div>

      {errorMsg && (
        <div className="mt-5 rounded-[8px] border border-[#E7B0A9] bg-[#FBE4E1] px-4 py-3 text-sm text-[#8E1B10]">
          {errorMsg}
        </div>
      )}

      {/* Overall Statistics */}
      <div className="mt-6 grid grid-cols-2 md:grid-cols-5 gap-3.5">
        <div className="bg-white border border-brand-border rounded-[10px] p-4">
          <div className="text-xs font-medium text-brand-muted">{t.adminMetricUploaded}</div>
          <div className="mt-2 text-2xl font-semibold text-brand-900 tabular-nums">
            {overview?.total_uploaded ?? 0}
          </div>
        </div>
        <div className="bg-white border border-brand-border rounded-[10px] p-4">
          <div className="text-xs font-medium text-brand-muted">{t.adminMetricProcessed}</div>
          <div className="mt-2 text-2xl font-semibold text-brand-900 tabular-nums">
            {overview?.total_processed ?? 0}
          </div>
        </div>
        <div className="bg-white border border-brand-border rounded-[10px] p-4">
          <div className="text-xs font-medium text-brand-muted">{t.adminMetricVerified}</div>
          <div className="mt-2 text-2xl font-semibold text-[#1E5410] tabular-nums">
            {overview?.total_verified ?? 0}
          </div>
        </div>
        <div className="bg-white border border-brand-border rounded-[10px] p-4">
          <div className="text-xs font-medium text-brand-muted">{t.adminMetricPending}</div>
          <div className="mt-2 text-2xl font-semibold text-[#7A5200] tabular-nums">
            {overview?.total_pending_verification ?? 0}
          </div>
        </div>
        <div className="bg-white border border-brand-border rounded-[10px] p-4">
          <div className="text-xs font-medium text-brand-muted">{t.adminMetricRejected}</div>
          <div className="mt-2 text-2xl font-semibold text-[#8E1B10] tabular-nums">
            {overview?.total_rejected ?? 0}
          </div>
        </div>
      </div>

      {/* Document Type Counts */}
      <div className="mt-3.5 grid grid-cols-1 sm:grid-cols-3 gap-3.5">
        <div className="bg-white border border-brand-border rounded-[10px] px-4 py-3 flex items-center justify-between">
          <span className="text-xs font-medium text-brand-muted">
            {getDocumentTypeDisplay("RTC", t, language, documentTypes)}
          </span>
          <span className="text-base font-semibold text-brand-900 tabular-nums">
            {overview?.document_type_counts?.RTC ?? 0}
          </span>
        </div>
        <div className="bg-white border border-brand-border rounded-[10px] px-4 py-3 flex items-center justify-between">
          <span className="text-xs font-medium text-brand-muted">
            {getDocumentTypeDisplay("CADASTRAL_MAP", t, language, documentTypes)}
          </span>
          <span className="text-base font-semibold text-brand-900 tabular-nums">
            {overview?.document_type_counts?.CADASTRAL_MAP ?? 0}
          </span>
        </div>
        <div className="bg-white border border-brand-border rounded-[10px] px-4 py-3 flex items-center justify-between">
          <span className="text-xs font-medium text-brand-muted">
            {getDocumentTypeDisplay("AGREEMENT_OF_SALE", t, language, documentTypes)}
          </span>
          <span className="text-base font-semibold text-brand-900 tabular-nums">
            {overview?.document_type_counts?.AGREEMENT_OF_SALE ?? 0}
          </span>
        </div>
      </div>

      {/* Complete Document Records */}
      <div className="mt-6 bg-white border border-brand-border rounded-[10px] overflow-hidden">
        <div className="px-5 py-4 border-b border-brand-border flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-brand-900">{t.adminAllRecordsTitle}</h2>
          <span className="text-xs font-medium text-brand-muted tabular-nums">
            {totalDocs} {totalDocs === 1 ? "record" : "records"}
          </span>
        </div>

        {/* Search & Filters */}
        <div className="p-4 border-b border-brand-border grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[1.5fr_1fr_1fr_1fr_1fr_auto] gap-3 items-end bg-[#FAFDF4]">
          <div>
            <label className="block text-xs font-medium text-brand-muted mb-1">
              {t.filterSearchLabel}
            </label>
            <div className="relative">
              <Search className="w-4 h-4 text-brand-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                value={searchText}
                onChange={(e) => {
                  setSearchText(e.target.value);
                  setPage(1);
                }}
                placeholder={t.adminSearchPlaceholder}
                className="w-full h-[38px] pl-9 pr-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-brand-muted mb-1">
              {t.adminFilterUploader}
            </label>
            <select
              value={uploaderFilter}
              onChange={(e) => {
                setUploaderFilter(e.target.value);
                setPage(1);
              }}
              className="w-full h-[38px] px-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
            >
              <option value="all">{t.filterAllUploaders}</option>
              {(overview?.uploaders || []).map((u) => (
                <option key={u.id} value={u.employee_id}>
                  {u.full_name} ({u.employee_id})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-brand-muted mb-1">
              {t.adminFilterVerifier}
            </label>
            <select
              value={verifierFilter}
              onChange={(e) => {
                setVerifierFilter(e.target.value);
                setPage(1);
              }}
              className="w-full h-[38px] px-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
            >
              <option value="all">{t.filterAllUploaders}</option>
              {(overview?.verifiers || []).map((v) => (
                <option key={v.id} value={v.employee_id}>
                  {v.full_name} ({v.employee_id})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-brand-muted mb-1">
              {t.filterDocTypeLabel}
            </label>
            <select
              value={docTypeFilter}
              onChange={(e) => {
                setDocTypeFilter(e.target.value);
                setPage(1);
              }}
              className="w-full h-[38px] px-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
            >
              <option value="all">{t.filterAllTypes}</option>
              <option value="RTC">RTC</option>
              <option value="CADASTRAL_MAP">Cadastral Map</option>
              <option value="AGREEMENT_OF_SALE">Agreement of Sale</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-brand-muted mb-1">
              {t.adminColStatus}
            </label>
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              className="w-full h-[38px] px-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
            >
              <option value="all">{t.filterAllStatusesShort}</option>
              <option value="UPLOADED">{t.adminStatusUploaded}</option>
              <option value="PROCESSING">{t.adminStatusProcessing}</option>
              <option value="PENDING">{t.adminStatusPending}</option>
              <option value="VERIFIED">{t.adminStatusVerified}</option>
              <option value="REJECTED">{t.adminStatusRejected}</option>
            </select>
          </div>

          <button
            type="button"
            onClick={resetFilters}
            className="h-[38px] px-4 rounded-[6px] border border-brand-border bg-white hover:border-brand-500 text-[13px] font-medium text-brand-900"
          >
            {t.resetFiltersButton}
          </button>

          <div className="sm:col-span-2 lg:col-span-6 flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <span className="text-xs font-medium text-brand-muted">{t.filterFromLabel}</span>
              <input
                type="date"
                value={dateFrom}
                onChange={(e) => {
                  setDateFrom(e.target.value);
                  setPage(1);
                }}
                className="h-[34px] px-2.5 border border-brand-border rounded-[6px] bg-white text-xs text-brand-900"
              />
            </div>
            <div className="flex items-center gap-2">
              <span className="text-xs font-medium text-brand-muted">{t.filterToLabel}</span>
              <input
                type="date"
                value={dateTo}
                onChange={(e) => {
                  setDateTo(e.target.value);
                  setPage(1);
                }}
                className="h-[34px] px-2.5 border border-brand-border rounded-[6px] bg-white text-xs text-brand-900"
              />
            </div>
          </div>
        </div>

        {/* Records Table */}
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="border-b border-brand-border bg-[#F9FBF3] text-xs font-semibold text-brand-muted">
                <th className="py-3 px-4 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => handleSort("filename")}
                    className="inline-flex items-center gap-1 hover:text-brand-900"
                  >
                    <span>{t.adminColDocId}</span>
                    {sortBy === "filename" && <span>{sortDir === "asc" ? "↑" : "↓"}</span>}
                  </button>
                </th>
                <th className="py-3 px-4 whitespace-nowrap">{t.adminColDocType}</th>
                <th className="py-3 px-4 whitespace-nowrap">{t.adminColUploadedBy}</th>
                <th className="py-3 px-4 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => handleSort("uploaded_at")}
                    className="inline-flex items-center gap-1 hover:text-brand-900"
                  >
                    <span>{t.adminColUploadDate}</span>
                    {sortBy === "uploaded_at" && <span>{sortDir === "asc" ? "↑" : "↓"}</span>}
                  </button>
                </th>
                <th className="py-3 px-4 whitespace-nowrap">{t.adminColVerifiedBy}</th>
                <th className="py-3 px-4 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => handleSort("verified_at")}
                    className="inline-flex items-center gap-1 hover:text-brand-900"
                  >
                    <span>{t.adminColVerifDate}</span>
                    {sortBy === "verified_at" && <span>{sortDir === "asc" ? "↑" : "↓"}</span>}
                  </button>
                </th>
                <th className="py-3 px-4 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => handleSort("status")}
                    className="inline-flex items-center gap-1 hover:text-brand-900"
                  >
                    <span>{t.adminColStatus}</span>
                    {sortBy === "status" && <span>{sortDir === "asc" ? "↑" : "↓"}</span>}
                  </button>
                </th>
              </tr>
            </thead>
            <tbody>
              {isLoading ? (
                Array.from({ length: 5 }).map((_, idx) => (
                  <tr key={idx} className="border-b border-brand-border/70 animate-pulse">
                    <td className="py-4 px-4" colSpan={7}>
                      <div className="h-4 bg-[#EEF2DD] rounded w-3/4" />
                    </td>
                  </tr>
                ))
              ) : docs.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-12 px-6 text-center text-sm text-brand-muted">
                    {t.adminEmptyDocs}
                  </td>
                </tr>
              ) : (
                docs.map((item) => {
                  const typeLabel = getDocumentTypeDisplay(
                    item.document_type,
                    t,
                    language,
                    documentTypes
                  );
                  const verifierDisplay =
                    item.verifier_name || item.assigned_verifier_name || null;
                  const verifierEmpDisplay =
                    item.verifier_employee_id || item.assigned_verifier_employee_id || null;

                  return (
                    <tr
                      key={item.id}
                      onClick={() => setSelectedDocId(item.id)}
                      className="border-b border-[#EDF1E4] last:border-b-0 hover:bg-[#FAFDF4] cursor-pointer transition-colors"
                    >
                      <td className="py-3.5 px-4">
                        <div className="font-mono text-xs font-semibold text-brand-900" title={item.id}>
                          {item.id.slice(0, 8)}...
                        </div>
                        <div className="text-xs text-brand-muted break-all mt-0.5">
                          {item.original_filename}
                        </div>
                      </td>
                      <td className="py-3.5 px-4 whitespace-nowrap">
                        <span className="inline-block px-2 py-0.5 rounded-[4px] bg-[#EEF2DD] text-[#2E4A27] text-[11px] font-medium">
                          {typeLabel}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 whitespace-nowrap">
                        <div className="text-[13px] font-medium text-brand-900">
                          {item.uploader_name}
                        </div>
                        <div className="text-[11px] font-mono text-brand-muted">
                          {item.uploader_employee_id}
                        </div>
                      </td>
                      <td className="py-3.5 px-4 text-[13px] text-brand-muted whitespace-nowrap">
                        {formatDateIST(item.uploaded_at, language, true)}
                      </td>
                      <td className="py-3.5 px-4 whitespace-nowrap">
                        {verifierDisplay ? (
                          <>
                            <div className="text-[13px] font-medium text-brand-900">
                              {verifierDisplay}
                            </div>
                            {verifierEmpDisplay && (
                              <div className="text-[11px] font-mono text-brand-muted">
                                {verifierEmpDisplay}
                              </div>
                            )}
                          </>
                        ) : (
                          <span className="text-xs text-brand-muted">—</span>
                        )}
                      </td>
                      <td className="py-3.5 px-4 text-[13px] text-brand-muted whitespace-nowrap">
                        {item.verified_at ? formatDateIST(item.verified_at, language, true) : "—"}
                      </td>
                      <td className="py-3.5 px-4 whitespace-nowrap">
                        {renderAdminStatusBadge(item.admin_status)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        <div className="px-5 py-3 border-t border-brand-border flex flex-wrap items-center justify-between gap-3 text-[13px] text-brand-muted">
          <span>
            {totalDocs > pageSize
              ? t.showingRange
                  .replace("{from}", String(fromIdx))
                  .replace("{to}", String(toIdx))
                  .replace("{total}", String(totalDocs))
              : `${totalDocs} ${totalDocs === 1 ? "document" : "documents"}`}
          </span>
          {totalDocs > pageSize && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="px-3 py-1.5 rounded-[6px] border border-brand-border bg-white text-brand-900 disabled:opacity-40"
              >
                {t.prevButton}
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="px-3 py-1.5 rounded-[6px] border border-brand-border bg-white text-brand-900 disabled:opacity-40"
              >
                {t.nextButton}
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Uploader & Verifier Activity Monitoring */}
      <div className="mt-6 grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Uploader Activity */}
        <div className="bg-white border border-brand-border rounded-[10px] overflow-hidden">
          <div className="px-5 py-3.5 border-b border-brand-border">
            <h2 className="text-base font-semibold text-brand-900">
              {t.adminUploaderActivityTitle}
            </h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-brand-border bg-[#F9FBF3] text-brand-muted font-semibold">
                  <th className="py-2.5 px-4">{t.adminFilterUploader}</th>
                  <th className="py-2.5 px-3 text-right">Uploaded</th>
                  <th className="py-2.5 px-3 text-right">Verified</th>
                  <th className="py-2.5 px-3 text-right">Pending</th>
                  <th className="py-2.5 px-3 text-right">Rejected</th>
                </tr>
              </thead>
              <tbody>
                {(overview?.uploader_activity || []).map((u) => (
                  <tr key={u.id} className="border-b border-[#EDF1E4] last:border-b-0">
                    <td className="py-2.5 px-4">
                      <div className="font-medium text-brand-900">{u.full_name}</div>
                      <div className="font-mono text-[11px] text-brand-muted">{u.employee_id}</div>
                    </td>
                    <td className="py-2.5 px-3 text-right font-semibold tabular-nums text-brand-900">
                      {u.total_uploaded}
                    </td>
                    <td className="py-2.5 px-3 text-right tabular-nums text-[#1E5410]">
                      {u.verified_count}
                    </td>
                    <td className="py-2.5 px-3 text-right tabular-nums text-[#7A5200]">
                      {u.pending_count}
                    </td>
                    <td className="py-2.5 px-3 text-right tabular-nums text-[#8E1B10]">
                      {u.rejected_count}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Verifier Activity */}
        <div className="bg-white border border-brand-border rounded-[10px] overflow-hidden">
          <div className="px-5 py-3.5 border-b border-brand-border">
            <h2 className="text-base font-semibold text-brand-900">
              {t.adminVerifierActivityTitle}
            </h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-brand-border bg-[#F9FBF3] text-brand-muted font-semibold">
                  <th className="py-2.5 px-4">{t.adminFilterVerifier}</th>
                  <th className="py-2.5 px-3 text-right">Assigned</th>
                  <th className="py-2.5 px-3 text-right">Verified</th>
                  <th className="py-2.5 px-3 text-right">Sent back</th>
                </tr>
              </thead>
              <tbody>
                {(overview?.verifier_activity || []).map((v) => (
                  <tr key={v.id} className="border-b border-[#EDF1E4] last:border-b-0">
                    <td className="py-2.5 px-4">
                      <div className="font-medium text-brand-900">{v.full_name}</div>
                      <div className="font-mono text-[11px] text-brand-muted">{v.employee_id}</div>
                    </td>
                    <td className="py-2.5 px-3 text-right font-semibold tabular-nums text-brand-900">
                      {v.currently_assigned}
                    </td>
                    <td className="py-2.5 px-3 text-right tabular-nums text-[#1E5410]">
                      {v.verified_count}
                    </td>
                    <td className="py-2.5 px-3 text-right tabular-nums text-[#7A5200]">
                      {v.sent_back_count}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Document Details & Verification History Modal */}
      {selectedDocId && (
        <div
          className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4"
          onClick={() => setSelectedDocId(null)}
        >
          <div
            className="bg-white border border-brand-border rounded-[10px] max-w-[760px] w-full max-h-[85vh] overflow-y-auto p-6 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 border-b border-brand-border pb-3">
              <div>
                <h3 className="text-base font-semibold text-brand-900">{t.adminModalTitle}</h3>
                <p className="text-xs font-mono text-brand-muted mt-0.5">{selectedDocId}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedDocId(null)}
                className="p-1.5 rounded-[6px] border border-brand-border text-brand-muted hover:text-brand-900"
                aria-label={t.adminModalClose}
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {isDetailLoading || !detailData ? (
              <div className="py-10 text-center text-sm text-brand-muted">Loading...</div>
            ) : (
              <div className="mt-4 space-y-5 text-xs">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 bg-[#FAFDF4] border border-brand-border rounded-[8px] p-4">
                  <div>
                    <span className="text-brand-muted">{t.colFilename}:</span>{" "}
                    <b className="text-brand-900 break-all">{detailData.original_filename}</b>
                  </div>
                  <div>
                    <span className="text-brand-muted">{t.drawerSizeLabel}:</span>{" "}
                    <b className="text-brand-900">{formatFileSize(detailData.file_size)}</b>
                  </div>
                  <div>
                    <span className="text-brand-muted">{t.adminColUploadedBy}:</span>{" "}
                    <b className="text-brand-900">
                      {detailData.uploader_name} ({detailData.uploader_employee_id})
                    </b>
                  </div>
                  <div>
                    <span className="text-brand-muted">{t.adminColUploadDate}:</span>{" "}
                    <b className="text-brand-900">
                      {formatDateIST(detailData.uploaded_at, language, true)}
                    </b>
                  </div>
                  <div>
                    <span className="text-brand-muted">{t.adminColVerifiedBy}:</span>{" "}
                    <b className="text-brand-900">
                      {detailData.verifier_name
                        ? `${detailData.verifier_name} (${detailData.verifier_employee_id || "—"})`
                        : "—"}
                    </b>
                  </div>
                  <div>
                    <span className="text-brand-muted">{t.adminColVerifDate}:</span>{" "}
                    <b className="text-brand-900">
                      {detailData.verified_at
                        ? formatDateIST(detailData.verified_at, language, true)
                        : "—"}
                    </b>
                  </div>
                  <div className="sm:col-span-2 flex items-center justify-between pt-1">
                    <div>
                      <span className="text-brand-muted mr-2">{t.adminColStatus}:</span>
                      {renderAdminStatusBadge(detailData.admin_status)}
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        handleDownloadFile(detailData.id, detailData.original_filename)
                      }
                      className="inline-flex items-center gap-1.5 border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-3 py-1.5 text-xs font-medium text-brand-900"
                    >
                      <Download className="w-3.5 h-3.5" />
                      <span>{t.btnDownloadOriginal}</span>
                    </button>
                  </div>
                  {detailData.failure_reason && (
                    <div className="sm:col-span-2 text-[#8E1B10] bg-[#FBE4E1] rounded-[6px] px-3 py-2">
                      {detailData.failure_reason}
                    </div>
                  )}
                </div>

                {/* Extracted Fields */}
                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-brand-muted mb-2">
                    {t.adminModalFieldsTitle} ({detailData.fields.length})
                  </h4>
                  {detailData.fields.length === 0 ? (
                    <p className="text-brand-muted italic">No extracted fields recorded.</p>
                  ) : (
                    <div className="border border-brand-border rounded-[8px] overflow-hidden">
                      <table className="w-full text-left border-collapse">
                        <thead>
                          <tr className="bg-[#F9FBF3] border-b border-brand-border text-brand-muted">
                            <th className="py-2 px-3">Field</th>
                            <th className="py-2 px-3">Extracted / Normalized</th>
                            <th className="py-2 px-3">Verified Value</th>
                            <th className="py-2 px-3 text-right">Conf</th>
                          </tr>
                        </thead>
                        <tbody>
                          {detailData.fields.map((f) => (
                            <tr key={f.id} className="border-b border-[#EDF1E4] last:border-b-0">
                              <td className="py-2 px-3 font-mono font-medium text-brand-900">
                                {f.field_key}
                              </td>
                              <td className="py-2 px-3 text-brand-muted">
                                {f.normalized_value || f.extracted_value || "—"}
                              </td>
                              <td className="py-2 px-3 text-brand-900 font-medium">
                                {f.corrected_value || "—"}
                              </td>
                              <td className="py-2 px-3 text-right font-mono">
                                {(f.ocr_confidence * 100).toFixed(0)}%
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>

                {/* Verification History */}
                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-brand-muted mb-2">
                    {t.adminModalHistoryTitle} ({detailData.verification_history.length})
                  </h4>
                  {detailData.verification_history.length === 0 ? (
                    <p className="text-brand-muted italic">No verification actions logged yet.</p>
                  ) : (
                    <div className="space-y-2">
                      {detailData.verification_history.map((h) => (
                        <div
                          key={h.id}
                          className="border border-brand-border rounded-[6px] px-3 py-2 flex flex-wrap items-center justify-between gap-2"
                        >
                          <div>
                            <span className="font-semibold text-brand-900">{h.action}</span>
                            {h.field_key && (
                              <span className="ml-2 font-mono text-brand-muted">[{h.field_key}]</span>
                            )}
                            <span className="ml-2 text-brand-muted">
                              by {h.verifier_name}
                              {h.verifier_employee_id ? ` (${h.verifier_employee_id})` : ""}
                            </span>
                            {h.remarks && (
                              <div className="text-brand-muted mt-0.5">Remarks: {h.remarks}</div>
                            )}
                          </div>
                          <span className="text-brand-muted whitespace-nowrap">
                            {formatDateIST(h.created_at, language, true)}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
