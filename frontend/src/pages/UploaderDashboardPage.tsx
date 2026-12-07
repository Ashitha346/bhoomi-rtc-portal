import React, { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Plus, RefreshCw, Search } from "lucide-react";
import { API_BASE, useAuth } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import { DocumentDetailDrawer } from "../components/DocumentDetailDrawer";
import {
  type DocumentTypeOption,
  type UploadConfig,
  type UploaderAnalyticsData,
  type UploaderDocumentItem,
  type UploaderStatusGroup,
  formatDateIST,
  formatFileSize,
  formatTodayBannerIST,
  getDocumentTypeDisplay,
  getGreetingIST,
  getUploaderBadgeInfo,
} from "../utils/uploaderHelpers";

type DashboardSortKey = "name" | "uploaded" | "size" | "status";

export const UploaderDashboardPage: React.FC = () => {
  const { token, employee } = useAuth();
  const { t, language } = useLanguage();
  const navigate = useNavigate();

  const [analytics, setAnalytics] = useState<UploaderAnalyticsData | null>(null);
  const [documents, setDocuments] = useState<UploaderDocumentItem[]>([]);
  const [totalDocs, setTotalDocs] = useState(0);

  const [statusGroup, setStatusGroup] = useState<UploaderStatusGroup>("all");
  const [docTypeFilter, setDocTypeFilter] = useState("ALL");
  const [documentTypes, setDocumentTypes] = useState<DocumentTypeOption[]>([]);
  const [searchInput, setSearchInput] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [sortBy, setSortBy] = useState<DashboardSortKey>("uploaded");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const pageSize = 6;

  const [loadingStats, setLoadingStats] = useState(true);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  // Debounce search query
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(searchInput.trim());
      setPage(1);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const fetchStats = useCallback(async () => {
    if (!token) return;
    setLoadingStats(true);
    try {
      const res = await fetch(`${API_BASE}/analytics/uploader`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data: UploaderAnalyticsData = await res.json();
        setAnalytics(data);
      }
    } catch {
      // Handled silently; table surfaces fetch errors
    } finally {
      setLoadingStats(false);
    }
  }, [token]);

  const fetchDocuments = useCallback(async () => {
    if (!token) return;
    setLoadingList(true);
    setListError(null);
    try {
      const params = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
        sort_by: sortBy,
        sort_dir: sortDir,
      });
      if (statusGroup !== "all") params.set("status_group", statusGroup);
      if (docTypeFilter !== "ALL") params.set("document_type", docTypeFilter);
      if (debouncedQuery) params.set("q", debouncedQuery);

      const res = await fetch(`${API_BASE}/documents?${params.toString()}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        throw new Error(t.loadErrorMsg);
      }
      const data = await res.json();
      setDocuments(data.items || []);
      setTotalDocs(data.total || 0);
    } catch {
      setListError(t.loadErrorMsg);
    } finally {
      setLoadingList(false);
    }
  }, [token, page, sortBy, sortDir, statusGroup, docTypeFilter, debouncedQuery, t.loadErrorMsg]);

  useEffect(() => {
    if (!token) return;
    fetch(`${API_BASE}/documents/config`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: UploadConfig | null) => {
        if (data?.document_types) setDocumentTypes(data.document_types);
      })
      .catch(() => {});
  }, [token]);

  useEffect(() => {
    fetchStats();
  }, [fetchStats]);

  useEffect(() => {
    fetchDocuments();
  }, [fetchDocuments]);

  // Auto-refresh every 30s ONLY while >= 1 document is in progress AND tab is visible
  const inProgressCount = analytics?.group_counts?.in_progress ?? 0;
  useEffect(() => {
    if (inProgressCount <= 0) return;

    const intervalId = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        fetchStats();
        fetchDocuments();
      }
    }, 30000);

    return () => window.clearInterval(intervalId);
  }, [inProgressCount, fetchStats, fetchDocuments]);

  const handleFilterSelect = (group: UploaderStatusGroup, shouldScroll = false) => {
    setStatusGroup(group);
    setPage(1);
    if (shouldScroll) {
      searchInputRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  };

  const handleSort = (col: DashboardSortKey) => {
    if (sortBy === col) {
      setSortDir((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(col);
      setSortDir(col === "name" ? "asc" : "desc");
    }
    setPage(1);
  };

  const totalAll = analytics?.group_counts?.all ?? 0;
  const totalVerified = analytics?.group_counts?.verified ?? 0;
  const totalInProgress = analytics?.group_counts?.in_progress ?? 0;
  const totalAttention = analytics?.group_counts?.attention ?? 0;

  const dailyUploads = analytics?.daily_uploads ?? [];
  const maxDailyCount = Math.max(...dailyUploads.map((d) => d.count), 1);

  const badgeCounts = analytics?.badge_counts ?? {
    VERIFIED: 0,
    AWAITING_VERIFICATION: 0,
    OCR_PROCESSING: 0,
    FAILED: 0,
  };

  const donutSegments = [
    { label: t.badgeVERIFIED, count: badgeCounts.VERIFIED, color: "#266210" },
    { label: t.badgeAWAITING_VERIFICATION, count: badgeCounts.AWAITING_VERIFICATION, color: "#90B800" },
    { label: t.badgeOCR_PROCESSING, count: badgeCounts.OCR_PROCESSING, color: "#E1E100" },
    { label: t.badgeFAILED, count: badgeCounts.FAILED, color: "#D9645A" },
  ];

  const donutRadius = 56;
  const donutCircumference = 2 * Math.PI * donutRadius;
  let donutOffset = 0;

  const totalPages = Math.max(1, Math.ceil(totalDocs / pageSize));
  const startIdx = totalDocs === 0 ? 0 : (page - 1) * pageSize + 1;
  const endIdx = Math.min(totalDocs, page * pageSize);

  const kpiCards: Array<{
    key: UploaderStatusGroup;
    label: string;
    value: number;
    caption: string;
    warn: boolean;
  }> = [
    {
      key: "all",
      label: t.kpiTotalUploaded,
      value: totalAll,
      caption: t.kpiTotalSub,
      warn: false,
    },
    {
      key: "verified",
      label: t.kpiVerified,
      value: totalVerified,
      caption: t.kpiVerifiedSub,
      warn: false,
    },
    {
      key: "in_progress",
      label: t.kpiInProgress,
      value: totalInProgress,
      caption: t.kpiInProgressSub,
      warn: false,
    },
    {
      key: "attention",
      label: t.kpiAttention,
      value: totalAttention,
      caption: t.kpiAttentionSub,
      warn: totalAttention > 0,
    },
  ];

  const filterChips: Array<{ key: UploaderStatusGroup; label: string; count: number }> = [
    { key: "all", label: t.chipAll, count: totalAll },
    { key: "verified", label: t.chipVerified, count: totalVerified },
    { key: "in_progress", label: t.chipInProgress, count: totalInProgress },
    { key: "attention", label: t.chipAttention, count: totalAttention },
  ];

  const columns: Array<{ key: DashboardSortKey; label: string }> = [
    { key: "name", label: t.colDocument },
    { key: "uploaded", label: t.colUploaded },
    { key: "size", label: t.colFileSize },
    { key: "status", label: t.colStatus },
  ];

  return (
    <div className="max-w-[1240px] mx-auto px-4 sm:px-8 pt-7 pb-12">
      {/* Greeting Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-5">
        <div>
          <h1 className="text-[26px] font-semibold text-brand-900 m-0">
            {getGreetingIST(t)}, {employee?.full_name || ""}
          </h1>
          <div className="text-sm text-brand-muted mt-1">
            {formatTodayBannerIST(language)}
          </div>
        </div>
        <button
          type="button"
          onClick={() => navigate("/uploader/upload")}
          className="bg-brand-700 hover:bg-brand-900 text-white rounded-[6px] px-[18px] py-[11px] font-semibold text-sm inline-flex items-center justify-center gap-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-brand-500 transition-colors shrink-0"
        >
          <Plus className="w-4 h-4" strokeWidth={2.2} />
          <span>{t.uploadNewDocumentBtn}</span>
        </button>
      </div>

      {/* Four Clickable KPI Cards (No Sparklines) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-4">
        {kpiCards.map((card) => {
          const isSelected = statusGroup === card.key;
          return (
            <button
              key={card.key}
              type="button"
              onClick={() => handleFilterSelect(card.key, true)}
              className={`bg-white rounded-[8px] px-5 pt-[18px] pb-3.5 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${
                isSelected
                  ? "border border-brand-700 ring-1 ring-brand-700"
                  : "border border-brand-border hover:border-brand-500"
              }`}
            >
              <div className="text-xs font-semibold tracking-[0.04em] uppercase text-brand-muted">
                {card.label}
              </div>
              <div
                className={`text-[36px] font-semibold leading-[1.1] mt-2 tabular-nums ${
                  card.warn ? "text-[#B42318]" : "text-brand-900"
                }`}
              >
                {loadingStats && !analytics ? "—" : card.value}
              </div>
              <div className="text-[12.5px] text-brand-muted mt-1.5">
                {card.caption}
              </div>
            </button>
          );
        })}
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-[7fr_5fr] gap-4 mb-4">
        {/* 14-Day Uploads Per Day Bar Chart */}
        <section className="bg-white border border-brand-border rounded-[8px] px-[22px] py-5">
          <h2 className="text-base font-semibold text-brand-900 m-0">
            {t.chartUploadsTitle}
          </h2>
          <div className="text-[12.5px] text-brand-muted mt-0.5">
            {t.chartUploadsSub}
          </div>

          <div
            className="flex items-end gap-2 sm:gap-2.5 h-[150px] mt-[18px] pb-[22px] relative border-b border-brand-border"
            aria-label={t.chartUploadsTitle}
          >
            {dailyUploads.length > 0 ? (
              dailyUploads.map((item) => {
                const heightPct = item.count > 0 ? Math.max(4, (item.count / maxDailyCount) * 100) : 0;
                return (
                  <div
                    key={item.date}
                    className="flex-1 flex flex-col justify-end items-center h-full relative"
                    title={`${item.label}: ${item.count}`}
                  >
                    {item.count > 0 && (
                      <em className="not-italic text-[11px] font-semibold mb-1 text-brand-900 tabular-nums">
                        {item.count}
                      </em>
                    )}
                    <div
                      className={`w-full max-w-[26px] rounded-t-[3px] min-h-[2px] ${
                        item.is_today ? "bg-brand-700" : "bg-brand-500"
                      }`}
                      style={{ height: `${heightPct}%` }}
                    />
                    <span className="absolute bottom-[-20px] text-[11px] text-brand-muted tabular-nums">
                      {item.day}
                    </span>
                  </div>
                );
              })
            ) : (
              <div className="w-full h-full flex items-center justify-center text-xs text-brand-muted">
                {loadingStats ? "…" : "0"}
              </div>
            )}
          </div>
        </section>

        {/* Document Status Donut + Legend */}
        <section className="bg-white border border-brand-border rounded-[8px] px-[22px] py-5">
          <h2 className="text-base font-semibold text-brand-900 m-0">
            {t.chartStatusTitle}
          </h2>
          <div className="text-[12.5px] text-brand-muted mt-0.5">
            {t.chartStatusSub}
          </div>

          <div className="flex flex-col sm:flex-row items-center gap-6 mt-3.5">
            <svg
              width="150"
              height="150"
              viewBox="0 0 150 150"
              className="shrink-0"
              role="img"
              aria-label={t.chartStatusTitle}
            >
              <circle
                cx="75"
                cy="75"
                r={donutRadius}
                fill="none"
                stroke="#EEF2DD"
                strokeWidth="18"
              />
              {totalAll > 0 &&
                donutSegments.map((seg) => {
                  if (seg.count <= 0) return null;
                  const segLen = (seg.count / totalAll) * donutCircumference;
                  const dashArray = `${Math.max(1, segLen - 2)} ${
                    donutCircumference - Math.max(1, segLen - 2)
                  }`;
                  const offset = -donutOffset;
                  donutOffset += segLen;
                  return (
                    <circle
                      key={seg.label}
                      cx="75"
                      cy="75"
                      r={donutRadius}
                      fill="none"
                      stroke={seg.color}
                      strokeWidth="18"
                      strokeDasharray={dashArray}
                      strokeDashoffset={offset}
                      transform="rotate(-90 75 75)"
                    />
                  );
                })}
              <text
                x="75"
                y="73"
                textAnchor="middle"
                fontSize="26"
                fontWeight="600"
                fill="#063B00"
              >
                {totalAll}
              </text>
              <text
                x="75"
                y="91"
                textAnchor="middle"
                fontSize="11"
                fill="#2E4D1F"
              >
                {t.donutDocumentsLabel}
              </text>
            </svg>

            <div className="w-full sm:w-auto space-y-2 text-[13.5px] text-[#2E4A27]">
              {donutSegments.map((seg) => (
                <div
                  key={seg.label}
                  className="flex items-center gap-2 whitespace-nowrap"
                >
                  <span
                    className="w-2.5 h-2.5 rounded-[2px] inline-block shrink-0"
                    style={{ backgroundColor: seg.color }}
                    aria-hidden="true"
                  />
                  <span>{seg.label}</span>
                  <b className="ml-auto pl-4 font-semibold tabular-nums text-brand-900">
                    {seg.count}
                  </b>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>

      {/* My Documents Table Card */}
      <section className="bg-white border border-brand-border rounded-[8px] px-4 sm:px-[22px] py-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-base font-semibold text-brand-900 m-0">
            {t.myDocumentsTitle}
          </h2>
          <div className="flex items-center gap-3">
            <span className="text-[12.5px] text-brand-muted">
              {t.countOfDocuments
                .replace("{shown}", String(totalDocs))
                .replace("{total}", String(totalAll))}
            </span>
            <button
              type="button"
              onClick={() => {
                fetchStats();
                fetchDocuments();
              }}
              aria-label={t.refreshButton}
              className="inline-flex items-center gap-1.5 border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-2.5 py-1 text-xs font-medium text-brand-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${loadingList ? "animate-spin" : ""}`}
              />
              <span>{t.refreshButton}</span>
            </button>
          </div>
        </div>

        {/* Search, Document Type & Filter Chips */}
        <div className="flex flex-wrap items-center gap-3 my-4">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-4 h-4 text-brand-muted absolute left-3 top-[11px]" />
            <input
              ref={searchInputRef}
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder={t.searchPlaceholder}
              aria-label={t.searchPlaceholder}
              className="terra-login-input w-full h-[38px] border border-brand-border rounded-[6px] pl-9 pr-3 text-[13.5px] text-brand-900 bg-white focus:outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-500"
            />
          </div>

          <select
            value={docTypeFilter}
            onChange={(e) => {
              setDocTypeFilter(e.target.value);
              setPage(1);
            }}
            aria-label={t.filterDocTypeLabel}
            className="h-[38px] border border-brand-border rounded-[6px] px-3 text-[13.5px] text-brand-900 bg-white focus:outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-500"
          >
            <option value="ALL">{t.filterAllTypes}</option>
            {documentTypes.map((dt) => (
              <option key={dt.id} value={dt.id}>
                {language === "ka" ? dt.label_ka : dt.label_en}
              </option>
            ))}
          </select>

          <div className="flex flex-wrap gap-2">
            {filterChips.map((chip) => {
              const active = statusGroup === chip.key;
              return (
                <button
                  key={chip.key}
                  type="button"
                  onClick={() => handleFilterSelect(chip.key)}
                  className={`rounded-full px-3.5 py-[7px] text-[13px] font-medium border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${
                    active
                      ? "bg-brand-700 border-brand-700 text-white"
                      : "bg-white border-brand-border text-brand-900 hover:border-brand-500"
                  }`}
                >
                  {chip.label} {chip.count}
                </button>
              );
            })}
          </div>
        </div>

        {/* Table / Loading / Error / Empty */}
        {listError ? (
          <div className="py-10 text-center space-y-3">
            <p className="text-sm text-[#8E1B10]">{listError}</p>
            <button
              type="button"
              onClick={fetchDocuments}
              className="border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-4 py-2 text-xs font-medium text-brand-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            >
              {t.retryButton}
            </button>
          </div>
        ) : loadingList && documents.length === 0 ? (
          <div className="space-y-3 py-4 animate-pulse">
            {Array.from({ length: 4 }).map((_, idx) => (
              <div key={idx} className="h-11 bg-brand-surface rounded" />
            ))}
          </div>
        ) : documents.length === 0 ? (
          <div className="text-center py-9 text-brand-muted text-sm">
            {totalAll === 0 && !debouncedQuery && statusGroup === "all"
              ? t.emptyDashboardNoDocs
              : t.emptyDashboardFilter}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  {columns.map((col) => {
                    const arrow =
                      sortBy === col.key ? (sortDir === "asc" ? "↑" : "↓") : "↕";
                    return (
                      <th
                        key={col.key}
                        onClick={() => handleSort(col.key)}
                        className="text-left text-[11.5px] tracking-[0.04em] uppercase text-brand-muted font-semibold pb-2.5 pr-2.5 cursor-pointer select-none whitespace-nowrap hover:text-brand-900"
                      >
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleSort(col.key);
                          }}
                          className="inline-flex items-center gap-1 font-semibold uppercase focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 rounded"
                        >
                          <span>{col.label}</span>
                          <span className="opacity-60">{arrow}</span>
                        </button>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {documents.map((doc) => {
                  const badge = getUploaderBadgeInfo(doc.badge_status, t);
                  return (
                    <tr
                      key={doc.id}
                      onClick={() => setSelectedDocId(doc.id)}
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setSelectedDocId(doc.id);
                        }
                      }}
                      className="cursor-pointer hover:bg-[#F8FAEF] focus-visible:outline-none focus-visible:bg-[#F8FAEF]"
                    >
                      <td className="py-[13px] pr-2.5 border-t border-brand-border text-[13px] align-middle">
                        <div className="font-medium text-brand-900 break-all">
                          {doc.original_filename}
                        </div>
                        <div className="text-xs text-brand-muted mt-0.5 flex items-center gap-1.5 flex-wrap">
                          <span>{getDocumentTypeDisplay(doc.document_type, t, language, documentTypes)}</span>
                          <span aria-hidden="true">·</span>
                          <span className="font-mono">{doc.id.slice(0, 8)}</span>
                        </div>
                      </td>
                      <td className="py-[13px] pr-2.5 border-t border-brand-border text-[13px] text-brand-900 align-middle whitespace-nowrap">
                        {formatDateIST(doc.uploaded_at, language, false)}
                      </td>
                      <td className="py-[13px] pr-2.5 border-t border-brand-border text-[13px] text-brand-900 align-middle whitespace-nowrap">
                        {formatFileSize(doc.file_size)}
                      </td>
                      <td className="py-[13px] pr-2.5 border-t border-brand-border text-[13px] align-middle">
                        <span
                          className={`inline-block px-2.5 py-[3px] rounded-[4px] text-xs font-semibold whitespace-nowrap ${badge.className}`}
                        >
                          {badge.label}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        <div className="flex flex-wrap justify-between items-center gap-2 mt-3.5 text-brand-muted text-[13px]">
          <span>
            {totalDocs > 0
              ? t.showingRange
                  .replace("{from}", String(startIdx))
                  .replace("{to}", String(endIdx))
                  .replace("{total}", String(totalDocs))
              : ""}
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1 || loadingList}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="border border-brand-border bg-white rounded-[6px] px-3 py-1.5 text-[13px] text-brand-900 disabled:opacity-40 disabled:cursor-default hover:border-brand-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            >
              {t.prevButton}
            </button>
            <button
              type="button"
              disabled={page >= totalPages || loadingList}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="border border-brand-border bg-white rounded-[6px] px-3 py-1.5 text-[13px] text-brand-900 disabled:opacity-40 disabled:cursor-default hover:border-brand-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            >
              {t.nextButton}
            </button>
          </div>
        </div>
      </section>

      <DocumentDetailDrawer
        documentId={selectedDocId}
        onClose={() => setSelectedDocId(null)}
        showFailureActions={true}
        documentTypes={documentTypes}
      />
    </div>
  );
};
