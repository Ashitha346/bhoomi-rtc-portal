import React, { useEffect, useState, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth, API_BASE } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import { StatusBadge } from "../components/StatusBadge";
import {
  FileText,
  Clock,
  CheckCircle2,
  AlertTriangle,
  RotateCcw,
  ShieldCheck,
  ChevronRight,
  UserCheck,
  Lock,
  Filter,
  Calendar,
  Layers,
  Search,
  Timer,
} from "lucide-react";

interface QueueItem {
  id: string;
  document_type: string;
  original_filename: string;
  file_size: number;
  uploaded_at: string;
  claimed_at: string | null;
  assigned_verifier_id: string | null;
  assigned_verifier_name: string | null;
  processing_status: string;
  verification_status: string;
  uploader_name: string | null;
  overall_confidence: number | null;
  needs_review_count: number;
}

interface VerifierAnalytics {
  total_assigned: number;
  pending_verification: number;
  verified_documents: number;
  documents_requiring_correction: number;
  processed_today: number;
  average_verification_time_seconds: number | null;
  average_verification_time_formatted: string | null;
}

interface HistoryItem {
  document_id: string;
  original_filename: string;
  upload_date: string;
  verification_date: string | null;
  verification_status: string;
  processing_status: string;
  assigned_verifier_id: string | null;
  assigned_verifier_name: string | null;
  uploader_name: string | null;
}

export const VerifierDashboard: React.FC = () => {
  const { employee, token } = useAuth();
  const { t } = useLanguage();
  const navigate = useNavigate();

  // Queue state
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [isQueueLoading, setIsQueueLoading] = useState<boolean>(true);

  // Analytics state
  const [analytics, setAnalytics] = useState<VerifierAnalytics | null>(null);

  // History & Filters state
  const [historyItems, setHistoryItems] = useState<HistoryItem[]>([]);
  const [isHistoryLoading, setIsHistoryLoading] = useState<boolean>(true);
  const [filterDateFrom, setFilterDateFrom] = useState<string>("");
  const [filterDateTo, setFilterDateTo] = useState<string>("");
  const [filterStatus, setFilterStatus] = useState<string>("");
  const [filterUploader, setFilterUploader] = useState<string>("");
  const [filterDocId, setFilterDocId] = useState<string>("");

  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Fetch Queue
  const fetchQueue = useCallback(async () => {
    if (!token) return;
    setIsQueueLoading(true);
    try {
      const res = await fetch(`${API_BASE}/verification/queue`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setQueue(data.items || []);
      }
    } catch {
      setErrorMsg("Failed to load queue");
    } finally {
      setIsQueueLoading(false);
    }
  }, [token]);

  // Fetch Analytics
  const fetchAnalytics = useCallback(async () => {
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE}/analytics/verifier`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setAnalytics(data);
      }
    } catch {
      // Quiet fail or log
    }
  }, [token]);

  // Fetch History with filters
  const fetchHistory = useCallback(async () => {
    if (!token) return;
    setIsHistoryLoading(true);
    try {
      const params = new URLSearchParams();
      if (filterDateFrom) params.append("date_from", filterDateFrom);
      if (filterDateTo) params.append("date_to", filterDateTo);
      if (filterStatus) params.append("status", filterStatus);
      if (filterUploader) params.append("uploader_code", filterUploader);
      if (filterDocId) params.append("document_id", filterDocId);

      const res = await fetch(`${API_BASE}/analytics/verifier/history?${params.toString()}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setHistoryItems(data.items || []);
      }
    } catch {
      // History fetch fail
    } finally {
      setIsHistoryLoading(false);
    }
  }, [token, filterDateFrom, filterDateTo, filterStatus, filterUploader, filterDocId]);

  useEffect(() => {
    fetchQueue();
    fetchAnalytics();
    fetchHistory();
  }, [fetchQueue, fetchAnalytics, fetchHistory]);

  const handleClaimAndOpen = async (docId: string) => {
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE}/verification/documents/${docId}/claim`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json();
      if (!res.ok) {
        alert(data.detail?.message_en || "Could not claim document.");
        fetchQueue();
        return;
      }
      navigate(`/verifier/workspace/${docId}`);
    } catch {
      alert("Network error claiming document.");
    }
  };

  const resetFilters = () => {
    setFilterDateFrom("");
    setFilterDateTo("");
    setFilterStatus("");
    setFilterUploader("");
    setFilterDocId("");
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-8 py-6 space-y-6">
      {/* Top Header */}
      <div className="bg-white border border-bhoomi-border p-6 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-bhoomi-dark">
            {t.verifierDashboardTitle}
          </h2>
          <p className="text-xs text-bhoomi-secondary font-medium mt-1">
            {t.verifierDashboardSubtitle}
          </p>
        </div>
        <div className="flex items-center space-x-2 text-xs font-semibold bg-bhoomi-bg border border-bhoomi-border px-3 py-1.5 rounded text-bhoomi-primary">
          <ShieldCheck className="w-4 h-4 text-bhoomi-primary" />
          <span>
            {t.roleVerifier}: {employee?.full_name} ({employee?.employee_id})
          </span>
        </div>
      </div>

      {errorMsg && (
        <div className="bg-red-50 text-red-700 p-3 rounded text-xs border border-red-200">
          {errorMsg}
        </div>
      )}

      {/* Analytics Cards (Real SQL Metrics) */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        {/* Total Assigned */}
        <div className="bg-white border border-bhoomi-border p-3">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-semibold uppercase">
            <span>{t.metricTotalAssigned}</span>
            <UserCheck className="w-3.5 h-3.5 text-bhoomi-primary" />
          </div>
          <div className="text-xl font-bold text-bhoomi-dark mt-1">
            {analytics?.total_assigned ?? 0}
          </div>
        </div>

        {/* Pending Verification */}
        <div className="bg-white border border-bhoomi-border p-3">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-semibold uppercase">
            <span>{t.metricPendingVerification}</span>
            <Clock className="w-3.5 h-3.5 text-amber-600" />
          </div>
          <div className="text-xl font-bold text-amber-700 mt-1">
            {analytics?.pending_verification ?? 0}
          </div>
        </div>

        {/* Verified Documents */}
        <div className="bg-white border border-bhoomi-border p-3">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-semibold uppercase">
            <span>{t.metricVerifiedDocs}</span>
            <CheckCircle2 className="w-3.5 h-3.5 text-green-600" />
          </div>
          <div className="text-xl font-bold text-green-700 mt-1">
            {analytics?.verified_documents ?? 0}
          </div>
        </div>

        {/* Requiring Correction */}
        <div className="bg-white border border-bhoomi-border p-3">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-semibold uppercase">
            <span>{t.metricRequiringCorrection}</span>
            <AlertTriangle className="w-3.5 h-3.5 text-red-600" />
          </div>
          <div className="text-xl font-bold text-red-700 mt-1">
            {analytics?.documents_requiring_correction ?? 0}
          </div>
        </div>

        {/* Processed Today */}
        <div className="bg-white border border-bhoomi-border p-3">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-semibold uppercase">
            <span>{t.metricProcessedToday}</span>
            <Calendar className="w-3.5 h-3.5 text-bhoomi-secondary" />
          </div>
          <div className="text-xl font-bold text-bhoomi-secondary mt-1">
            {analytics?.processed_today ?? 0}
          </div>
        </div>

        {/* Average Verification Time */}
        <div className="bg-white border border-bhoomi-border p-3">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-semibold uppercase">
            <span>{t.metricAvgTime}</span>
            <Timer className="w-3.5 h-3.5 text-indigo-600" />
          </div>
          <div className="text-sm font-bold text-indigo-800 mt-1">
            {analytics?.average_verification_time_formatted ? (
              analytics.average_verification_time_formatted
            ) : (
              <span className="text-[11px] text-gray-400 font-normal">
                {t.metricNotEnoughData}
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Verification Queue (Open/Claim Action) */}
      <div className="bg-white border border-bhoomi-border">
        <div className="p-4 border-b border-bhoomi-border flex items-center justify-between bg-bhoomi-bg/30">
          <div className="flex items-center space-x-2">
            <Layers className="w-4 h-4 text-bhoomi-primary" />
            <h3 className="text-sm font-bold text-bhoomi-dark">{t.queueTitle}</h3>
          </div>
          <button
            onClick={() => {
              fetchQueue();
              fetchAnalytics();
            }}
            disabled={isQueueLoading}
            className="inline-flex items-center space-x-1 text-xs font-medium text-bhoomi-primary hover:text-bhoomi-dark"
          >
            <RotateCcw className={`w-3.5 h-3.5 ${isQueueLoading ? "animate-spin" : ""}`} />
            <span>{t.refreshList}</span>
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-gray-50 text-gray-600 font-semibold border-b border-gray-200 uppercase tracking-wider text-[11px]">
              <tr>
                <th className="py-3 px-4">{t.colFilename}</th>
                <th className="py-3 px-4">{t.colUploadDate}</th>
                <th className="py-3 px-4">{t.colClaimStatus}</th>
                <th className="py-3 px-4">{t.colOverallConf}</th>
                <th className="py-3 px-4">{t.colNeedsReview}</th>
                <th className="py-3 px-4">{t.colProcessingStatus}</th>
                <th className="py-3 px-4 text-right">{t.colActions}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {isQueueLoading ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-gray-400">
                    {t.loadingQueue}
                  </td>
                </tr>
              ) : queue.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-gray-400">
                    <CheckCircle2 className="w-6 h-6 mx-auto mb-1 text-bhoomi-accent opacity-60" />
                    <p>{t.noPendingDocs}</p>
                  </td>
                </tr>
              ) : (
                queue.map((item) => {
                  const isClaimedByMe = item.assigned_verifier_id === employee?.id;
                  const isClaimedByOther =
                    item.assigned_verifier_id && item.assigned_verifier_id !== employee?.id;

                  return (
                    <tr key={item.id} className="hover:bg-gray-50/70 transition-colors">
                      <td className="py-2.5 px-4 font-medium text-gray-900">
                        <div>{item.original_filename}</div>
                        <div className="flex items-center space-x-2 mt-0.5">
                          <span className="text-[10px] font-semibold px-1.5 py-0.2 bg-bhoomi-bg border border-bhoomi-border text-bhoomi-dark">
                            {item.document_type}
                          </span>
                          <span className="text-[10px] text-gray-400 font-mono">
                            ID: {item.id.slice(0, 8)}...
                          </span>
                        </div>
                      </td>
                      <td className="py-2.5 px-4 text-gray-600">
                        {new Date(item.uploaded_at).toLocaleString()}
                      </td>
                      <td className="py-2.5 px-4">
                        {item.assigned_verifier_id ? (
                          isClaimedByMe ? (
                            <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium bg-green-100 text-green-800 border border-green-200">
                              {t.claimedByYou}
                            </span>
                          ) : (
                            <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium bg-amber-100 text-amber-800 border border-amber-200">
                              <Lock className="w-3 h-3 mr-1" />
                              {t.claimedByOther}: {item.assigned_verifier_name}
                            </span>
                          )
                        ) : (
                          <span className="text-[11px] font-medium text-gray-500 bg-gray-100 px-2 py-0.5 rounded">
                            {t.unclaimed}
                          </span>
                        )}
                      </td>
                      <td className="py-2.5 px-4">
                        {item.overall_confidence !== null ? (
                          <span
                            className={`font-mono text-xs px-1.5 py-0.5 rounded ${
                              item.overall_confidence >= 0.4
                                ? "bg-green-50 text-green-700"
                                : "bg-red-50 text-red-700 font-bold"
                            }`}
                          >
                            {(item.overall_confidence * 100).toFixed(1)}%
                          </span>
                        ) : (
                          <span className="text-gray-400">—</span>
                        )}
                      </td>
                      <td className="py-2.5 px-4">
                        {item.needs_review_count > 0 ? (
                          <span className="inline-flex items-center text-amber-700 font-semibold bg-amber-50 border border-amber-200 px-1.5 py-0.5 rounded text-[11px]">
                            <AlertTriangle className="w-3 h-3 mr-1" />
                            {item.needs_review_count} fields
                          </span>
                        ) : (
                          <span className="text-green-700 font-medium">{t.noneText}</span>
                        )}
                      </td>
                      <td className="py-2.5 px-4">
                        <StatusBadge status={item.processing_status} />
                      </td>
                      <td className="py-2.5 px-4 text-right">
                        {isClaimedByOther ? (
                          <button
                            disabled
                            className="px-2.5 py-1 text-xs font-semibold bg-gray-100 text-gray-400 border border-gray-200 rounded cursor-not-allowed"
                          >
                            {t.locked}
                          </button>
                        ) : (
                          <button
                            onClick={() => handleClaimAndOpen(item.id)}
                            className="inline-flex items-center space-x-1 px-3 py-1 text-xs font-semibold bg-bhoomi-primary text-white hover:bg-bhoomi-dark transition-colors rounded shadow-sm"
                          >
                            <span>{isClaimedByMe ? t.btnContinue : t.btnClaim}</span>
                            <ChevronRight className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Verification History & Filter Section */}
      <div className="bg-white border border-bhoomi-border">
        <div className="p-4 border-b border-bhoomi-border bg-bhoomi-bg/30 flex items-center justify-between">
          <div className="flex items-center space-x-2">
            <FileText className="w-4 h-4 text-bhoomi-primary" />
            <h3 className="text-sm font-bold text-bhoomi-dark">{t.verifHistoryTitle}</h3>
          </div>
          <span className="text-xs text-gray-500 font-medium">
            {t.totalRecords}: {historyItems.length}
          </span>
        </div>

        {/* Filter Bar */}
        <div className="p-4 bg-gray-50/70 border-b border-gray-200">
          <div className="flex items-center space-x-1 text-xs font-bold text-gray-700 mb-2">
            <Filter className="w-3.5 h-3.5 text-bhoomi-primary" />
            <span>{t.filterTitle}</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-5 gap-3 text-xs">
            {/* Date From */}
            <div>
              <label className="block text-[11px] font-semibold text-gray-600 mb-1">
                {t.filterDateFrom}
              </label>
              <input
                type="date"
                value={filterDateFrom}
                onChange={(e) => setFilterDateFrom(e.target.value)}
                className="w-full p-1.5 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
              />
            </div>

            {/* Date To */}
            <div>
              <label className="block text-[11px] font-semibold text-gray-600 mb-1">
                {t.filterDateTo}
              </label>
              <input
                type="date"
                value={filterDateTo}
                onChange={(e) => setFilterDateTo(e.target.value)}
                className="w-full p-1.5 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
              />
            </div>

            {/* Status */}
            <div>
              <label className="block text-[11px] font-semibold text-gray-600 mb-1">
                {t.filterStatus}
              </label>
              <select
                value={filterStatus}
                onChange={(e) => setFilterStatus(e.target.value)}
                className="w-full p-1.5 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none bg-white"
              >
                <option value="">{t.filterAllStatuses}</option>
                <option value="PENDING_VERIFICATION">PENDING_VERIFICATION</option>
                <option value="UNDER_VERIFICATION">UNDER_VERIFICATION</option>
                <option value="VERIFIED">VERIFIED</option>
                <option value="REPROCESS_REQUIRED">REPROCESS_REQUIRED</option>
                <option value="PROCESSING_FAILED">PROCESSING_FAILED</option>
              </select>
            </div>

            {/* Uploader Code */}
            <div>
              <label className="block text-[11px] font-semibold text-gray-600 mb-1">
                {t.filterUploader}
              </label>
              <input
                type="text"
                placeholder="e.g. EMP_UP_001"
                value={filterUploader}
                onChange={(e) => setFilterUploader(e.target.value)}
                className="w-full p-1.5 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
              />
            </div>

            {/* Document ID */}
            <div>
              <label className="block text-[11px] font-semibold text-gray-600 mb-1">
                {t.filterDocId}
              </label>
              <div className="flex space-x-1">
                <input
                  type="text"
                  placeholder="Doc ID prefix..."
                  value={filterDocId}
                  onChange={(e) => setFilterDocId(e.target.value)}
                  className="w-full p-1.5 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
                />
                <button
                  onClick={resetFilters}
                  title={t.btnClearFilter}
                  className="px-2 py-1 bg-gray-200 hover:bg-gray-300 text-gray-700 rounded text-xs"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* History Table */}
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-gray-50 text-gray-600 font-semibold border-b border-gray-200 uppercase tracking-wider text-[11px]">
              <tr>
                <th className="py-3 px-4">{t.colDocId}</th>
                <th className="py-3 px-4">{t.colFilename}</th>
                <th className="py-3 px-4">{t.colUploadDate}</th>
                <th className="py-3 px-4">{t.colVerifDate}</th>
                <th className="py-3 px-4">{t.colVerificationStatus}</th>
                <th className="py-3 px-4">{t.colAssignedVerifier}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {isHistoryLoading ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-gray-400">
                    {t.loadingHistory}
                  </td>
                </tr>
              ) : historyItems.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-gray-400">
                    <Search className="w-6 h-6 mx-auto mb-1 text-gray-300" />
                    <p>{t.emptyVerifierHistory}</p>
                  </td>
                </tr>
              ) : (
                historyItems.map((h) => (
                  <tr key={h.document_id} className="hover:bg-gray-50/70 transition-colors">
                    <td className="py-2.5 px-4 font-mono text-gray-700 text-[11px]">
                      {h.document_id.slice(0, 10)}...
                    </td>
                    <td className="py-2.5 px-4 font-medium text-gray-900">
                      {h.original_filename}
                    </td>
                    <td className="py-2.5 px-4 text-gray-600">
                      {new Date(h.upload_date).toLocaleDateString()}
                    </td>
                    <td className="py-2.5 px-4 text-gray-600">
                      {h.verification_date ? (
                        new Date(h.verification_date).toLocaleDateString()
                      ) : (
                        <span className="text-gray-400 italic">Pending</span>
                      )}
                    </td>
                    <td className="py-2.5 px-4">
                      <StatusBadge status={h.verification_status} />
                    </td>
                    <td className="py-2.5 px-4 text-gray-700">
                      {h.assigned_verifier_name ? (
                        <span className="font-medium">{h.assigned_verifier_name}</span>
                      ) : (
                        <span className="text-gray-400 italic">Unassigned</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
