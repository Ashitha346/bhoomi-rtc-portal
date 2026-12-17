import React, { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { API_BASE, useAuth } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import {
  type DocumentTypeOption,
  formatDateIST,
  formatTodayBannerIST,
  getDocumentTypeDisplay,
  getGreetingIST,
} from "../utils/uploaderHelpers";
import {
  claimAndOpenDocument,
  type VerifierAnalyticsData,
} from "../utils/verifierHelpers";
import { RefreshCw } from "lucide-react";

export const VerifierDashboardPage: React.FC = () => {
  const { employee, token } = useAuth();
  const { language, t } = useLanguage();
  const navigate = useNavigate();

  const [documentTypes, setDocumentTypes] = useState<DocumentTypeOption[]>([]);
  const [analytics, setAnalytics] = useState<VerifierAnalyticsData | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [claimBanner, setClaimBanner] = useState<string | null>(null);
  const [hoveredSeg, setHoveredSeg] = useState<string | null>(null);
  const [claimingId, setClaimingId] = useState<string | null>(null);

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

  const fetchAnalytics = useCallback(
    async (silent = false) => {
      if (!token) return;
      if (!silent) {
        setIsLoading(true);
      }
      setErrorMsg(null);
      try {
        const res = await fetch(`${API_BASE}/analytics/verifier`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!res.ok) {
          throw new Error(t.errDashLoad);
        }
        const data: VerifierAnalyticsData = await res.json();
        setAnalytics(data);
      } catch {
        if (!silent) {
          setErrorMsg(t.errDashLoad);
        }
      } finally {
        if (!silent) {
          setIsLoading(false);
        }
      }
    },
    [token, t.errDashLoad]
  );

  useEffect(() => {
    fetchAnalytics(false);
  }, [fetchAnalytics]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        fetchAnalytics(true);
      }
    }, 30000);
    return () => window.clearInterval(timer);
  }, [fetchAnalytics]);

  const handleOpenAwaiting = async (docId: string) => {
    if (!token || claimingId) return;
    setClaimBanner(null);
    setClaimingId(docId);
    try {
      const res = await claimAndOpenDocument(token, docId);
      if (res.ok) {
        navigate(`/verifier/workspace/${docId}`);
        return;
      }
      if (res.conflict) {
        setClaimBanner(t.errClaimConflict);
        await fetchAnalytics(true);
      } else {
        setClaimBanner(t.errClaimFailed);
      }
    } finally {
      setClaimingId(null);
    }
  };

  const days = analytics?.verified_per_day || [];
  const maxDayCount = Math.max(1, ...days.map((d) => d.count));

  const verifiedTotal = analytics?.status_breakdown?.verified ?? 0;
  const inReviewTotal = analytics?.status_breakdown?.in_review ?? 0;
  const sentBackTotal = analytics?.status_breakdown?.sent_back ?? 0;
  const outcomeSum = verifiedTotal + inReviewTotal + sentBackTotal;

  const donutRadius = 56;
  const donutCircumference = 2 * Math.PI * donutRadius;
  const segments = [
    { key: "verified", label: t.donutLegendVerified, count: verifiedTotal, color: "#266210" },
    { key: "in_review", label: t.donutLegendInReview, count: inReviewTotal, color: "#90B800" },
    { key: "sent_back", label: t.donutLegendSentBack, count: sentBackTotal, color: "#D9A441" },
  ];

  let offset = 0;

  return (
    <div className="max-w-[1200px] mx-auto px-4 sm:px-8 pt-7 pb-14">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[24px] font-semibold tracking-[-0.015em] text-brand-900">
            {getGreetingIST(t)}
            {employee ? `, ${employee.full_name}` : ""}
          </h1>
          <p className="mt-1 text-sm text-brand-muted">{formatTodayBannerIST(language)}</p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => fetchAnalytics(false)}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-3.5 py-2.5 text-[13px] font-medium text-brand-900 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            <span>{t.refreshButton}</span>
          </button>

          <Link
            to="/verifier/documents"
            className="inline-flex items-center justify-center bg-brand-700 hover:bg-brand-900 text-white rounded-[6px] px-5 py-2.5 text-sm font-medium transition-colors"
          >
            {t.btnGoToVerification}
          </Link>
        </div>
      </div>

      {claimBanner && (
        <div
          role="status"
          className="mt-4 rounded-[8px] border border-[#E7B0A9] bg-[#FBE4E1] px-4 py-3 text-[13px] font-medium text-[#8E1B10]"
        >
          {claimBanner}
        </div>
      )}

      {errorMsg && (
        <div className="mt-6 bg-white border border-brand-border rounded-[10px] p-8 text-center">
          <p className="text-sm text-[#8E1B10] font-medium">{errorMsg}</p>
          <button
            type="button"
            onClick={() => fetchAnalytics(false)}
            className="mt-3 px-4 py-2 rounded-[6px] border border-brand-border text-xs font-medium text-brand-900 hover:border-brand-500"
          >
            {t.retryButton}
          </button>
        </div>
      )}

      {!errorMsg && (
        <>
          {/* KPI Cards */}
          <div className="mt-6 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
            <button
              type="button"
              onClick={() => navigate("/verifier/documents?claim=mine")}
              className="text-left bg-white border border-brand-border hover:border-brand-500 rounded-[10px] px-5 py-4.5 transition-colors"
            >
              <div className="text-[13px] text-brand-muted">{t.vkpiAssignedToMe}</div>
              <div className="mt-2 text-[32px] font-semibold leading-none tracking-[-0.02em] text-brand-900 tabular-nums">
                {isLoading ? "—" : analytics?.assigned_to_me ?? 0}
              </div>
              <div className="mt-2 text-xs text-brand-muted">{t.vkpiAssignedSub}</div>
            </button>

            <button
              type="button"
              onClick={() => navigate("/verifier/documents")}
              className="text-left bg-white border border-brand-border hover:border-brand-500 rounded-[10px] px-5 py-4.5 transition-colors"
            >
              <div className="text-[13px] text-brand-muted">{t.vkpiInQueue}</div>
              <div className="mt-2 text-[32px] font-semibold leading-none tracking-[-0.02em] text-brand-900 tabular-nums">
                {isLoading ? "—" : analytics?.pending_verification ?? 0}
              </div>
              <div className="mt-2 text-xs text-brand-muted">{t.vkpiInQueueSub}</div>
            </button>

            <button
              type="button"
              onClick={() => navigate("/verifier/history?status=verified")}
              className="text-left bg-white border border-brand-border hover:border-brand-500 rounded-[10px] px-5 py-4.5 transition-colors"
            >
              <div className="text-[13px] text-brand-muted">{t.vkpiVerifiedByMe}</div>
              <div className="mt-2 text-[32px] font-semibold leading-none tracking-[-0.02em] text-brand-900 tabular-nums">
                {isLoading ? "—" : analytics?.verified ?? 0}
              </div>
              <div className="mt-2 text-xs text-brand-muted">{t.vkpiVerifiedByMeSub}</div>
            </button>

            <button
              type="button"
              onClick={() => navigate("/verifier/documents?sort=fields_to_check")}
              className="text-left bg-white border border-brand-border hover:border-brand-500 rounded-[10px] px-5 py-4.5 transition-colors"
            >
              <div className="text-[13px] text-brand-muted">{t.vkpiFlagged}</div>
              <div
                className={`mt-2 text-[32px] font-semibold leading-none tracking-[-0.02em] tabular-nums ${
                  (analytics?.needs_correction ?? 0) > 0
                    ? "text-[#8E1B10]"
                    : "text-brand-900"
                }`}
              >
                {isLoading ? "—" : analytics?.needs_correction ?? 0}
              </div>
              <div className="mt-2 text-xs text-brand-muted">{t.vkpiFlaggedSub}</div>
            </button>
          </div>

          {/* Today Period Strip */}
          <div className="mt-4 bg-white border border-brand-border rounded-[10px] px-5 py-3.5 flex flex-wrap items-center gap-x-8 gap-y-2 text-[13px] text-brand-muted">
            <strong className="text-brand-900 font-semibold">{t.periodToday}</strong>
            <span>
              {t.periodProcessedToday}{" "}
              <b className="text-brand-900 font-semibold tabular-nums">
                {analytics?.processed_today ?? 0}
              </b>
            </span>
            <span>
              {t.periodAvgTime}{" "}
              <b className="text-brand-900 font-semibold">
                {analytics?.average_verification_time_formatted || t.metricNotEnoughData}
              </b>
            </span>
          </div>

          {/* Charts */}
          <div className="mt-4 grid grid-cols-1 lg:grid-cols-[1.45fr_1fr] gap-4">
            {/* Bar chart */}
            <div className="bg-white border border-brand-border rounded-[10px] p-5">
              <div className="flex items-baseline justify-between mb-4">
                <h2 className="text-[15px] font-semibold text-brand-900">
                  {t.chartVerifiedPerDay}
                </h2>
                <span className="text-xs text-brand-muted">{t.chartUploadsSub}</span>
              </div>
              <div className="h-[150px] pt-5 flex items-end gap-1.5 border-b border-brand-border pb-1.5">
                {days.map((d) => {
                  const pct = d.count > 0 ? Math.max(8, (d.count / maxDayCount) * 100) : 0;
                  return (
                    <div
                      key={d.date}
                      title={`${d.label}: ${d.count}`}
                      className="flex-1 h-full flex flex-col justify-end items-center relative group"
                    >
                      {d.count > 0 && (
                        <span className="text-[11px] font-medium text-brand-900 mb-0.5 tabular-nums">
                          {d.count}
                        </span>
                      )}
                      <div
                        style={{ height: `${pct}%` }}
                        className={`w-full rounded-t-[4px] transition-colors ${
                          d.is_today
                            ? "bg-brand-700"
                            : "bg-[#C7D6B8] group-hover:bg-brand-500"
                        }`}
                      />
                    </div>
                  );
                })}
              </div>
              <div className="flex gap-1.5 pt-1.5">
                {days.map((d) => (
                  <div
                    key={d.date}
                    className={`flex-1 text-center text-[11px] tabular-nums ${
                      d.is_today ? "font-semibold text-brand-900" : "text-brand-muted"
                    }`}
                  >
                    {d.day}
                  </div>
                ))}
              </div>
            </div>

            {/* Donut chart */}
            <div className="bg-white border border-brand-border rounded-[10px] p-5">
              <div className="flex items-baseline justify-between mb-4">
                <h2 className="text-[15px] font-semibold text-brand-900">
                  {t.chartMyOutcomes}
                </h2>
                <span className="text-xs text-brand-muted">
                  {outcomeSum} {t.donutDocumentsLabel}
                </span>
              </div>
              <div className="flex items-center gap-6 py-1">
                <svg width="150" height="150" viewBox="0 0 150 150" className="shrink-0">
                  <circle
                    cx="75"
                    cy="75"
                    r={donutRadius}
                    fill="none"
                    stroke="#EEF2DD"
                    strokeWidth="18"
                  />
                  {outcomeSum > 0 &&
                    segments.map((seg) => {
                      if (seg.count <= 0) return null;
                      const segLen = (seg.count / outcomeSum) * donutCircumference;
                      const dash = Math.max(0, segLen - (segments.filter((s) => s.count > 0).length > 1 ? 2 : 0));
                      const currentOff = offset;
                      offset += segLen;
                      return (
                        <circle
                          key={seg.key}
                          cx="75"
                          cy="75"
                          r={donutRadius}
                          fill="none"
                          stroke={seg.color}
                          strokeWidth={hoveredSeg === seg.key ? "21" : "18"}
                          strokeDasharray={`${dash} ${donutCircumference - dash}`}
                          strokeDashoffset={-currentOff}
                          transform="rotate(-90 75 75)"
                          onMouseEnter={() => setHoveredSeg(seg.key)}
                          onMouseLeave={() => setHoveredSeg(null)}
                          className="transition-all cursor-pointer"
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
                    {outcomeSum}
                  </text>
                  <text
                    x="75"
                    y="91"
                    textAnchor="middle"
                    fontSize="11"
                    fill="#4E6B45"
                  >
                    {t.donutDocumentsLabel}
                  </text>
                </svg>

                <div className="flex-1 space-y-2.5 text-[13px]">
                  {segments.map((seg) => (
                    <div
                      key={seg.key}
                      onMouseEnter={() => setHoveredSeg(seg.key)}
                      onMouseLeave={() => setHoveredSeg(null)}
                      className={`flex items-center gap-2 rounded px-1.5 py-0.5 transition-colors ${
                        hoveredSeg === seg.key ? "bg-[#F9FBF3]" : ""
                      }`}
                    >
                      <span
                        className="w-2.5 h-2.5 rounded-[3px] shrink-0"
                        style={{ backgroundColor: seg.color }}
                      />
                      <span className="text-brand-900">{seg.label}</span>
                      <b className="ml-auto text-brand-900 font-semibold tabular-nums">
                        {seg.count}
                      </b>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>

          {/* Awaiting Your Review */}
          <div className="mt-4 bg-white border border-brand-border rounded-[10px]">
            <div className="px-5 py-4 border-b border-brand-border flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-baseline gap-2.5">
                <h2 className="text-base font-semibold text-brand-900">
                  {t.awaitingYourReview}
                </h2>
                <span className="text-[13px] text-brand-muted">{t.awaitingSub}</span>
              </div>
              <Link
                to="/verifier/documents"
                className="text-[13px] font-medium text-brand-700 hover:underline"
              >
                {t.viewAllLink}
              </Link>
            </div>

            {isLoading ? (
              <div className="p-5 space-y-3 animate-pulse">
                {[1, 2].map((i) => (
                  <div key={i} className="h-10 bg-[#EEF2DD] rounded" />
                ))}
              </div>
            ) : !analytics?.awaiting_review?.length ? (
              <div className="p-8 text-center text-sm text-brand-muted">
                {t.emptyAwaitingReview}
              </div>
            ) : (
              <div>
                {analytics.awaiting_review.map((doc) => {
                  const typeLabel = getDocumentTypeDisplay(
                    doc.document_type,
                    t,
                    language,
                    documentTypes
                  );
                  return (
                    <div
                      key={doc.id}
                      className="px-5 py-3 border-b border-[#EDF1E4] last:border-b-0 flex flex-wrap items-center gap-3.5"
                    >
                      <div className="flex-1 min-w-[200px]">
                        <div className="text-sm font-medium text-brand-900 break-all">
                          {doc.original_filename}
                        </div>
                        <div className="mt-1 flex items-center gap-2 text-xs text-brand-muted">
                          <span className="inline-block px-1.5 py-0.5 rounded-[4px] bg-[#EEF2DD] text-[#2E4A27] text-[11px] font-medium">
                            {typeLabel}
                          </span>
                          <span>
                            {t.colUploaded} {formatDateIST(doc.uploaded_at, language, true)}
                          </span>
                          {(doc.uploader_name || doc.uploaded_by_employee_id) && (
                            <span className="font-mono">
                              ·{" "}
                              {doc.uploader_name
                                ? `${doc.uploader_name}${doc.uploaded_by_employee_id ? ` (${doc.uploaded_by_employee_id})` : ""}`
                                : doc.uploaded_by_employee_id}
                            </span>
                          )}
                        </div>
                      </div>

                      {doc.fields_to_check > 0 && (
                        <span
                          className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${
                            doc.fields_to_check >= 3
                              ? "bg-[#FBE4E1] text-[#8E1B10]"
                              : "bg-[#FFF3CD] text-[#7A5200]"
                          }`}
                        >
                          {t.nToCheck.replace("{n}", String(doc.fields_to_check))}
                        </span>
                      )}

                      <button
                        type="button"
                        disabled={claimingId === doc.id}
                        onClick={() => handleOpenAwaiting(doc.id)}
                        className="border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-3 py-1.5 text-xs font-medium text-brand-900 transition-colors disabled:opacity-60"
                      >
                        {doc.claimed_by_me ? t.btnContinueReview : t.btnStartReview}
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
};
