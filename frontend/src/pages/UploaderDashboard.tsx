import React, { useEffect, useState, useRef } from "react";
import { useAuth, API_BASE } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import { StatusBadge } from "../components/StatusBadge";
import { CadastralMapViewer, type CadastralMapData } from "../components/CadastralMapViewer";
import {
  UploadCloud,
  FileText,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  Download,
  Calendar,
  Layers,
  FileCheck,
  Map as MapIcon,
  X,
} from "lucide-react";

interface AnalyticsData {
  total_uploaded: number;
  uploaded_today: number;
  uploaded_this_week: number;
  uploaded_this_month: number;
  successfully_processed: number;
  currently_processing: number;
  pending_ocr: number;
  failed_uploads: number;
}

interface DocumentItem {
  id: string;
  document_type: string;
  original_filename: string;
  file_size: number;
  processing_status: string;
  verification_status: string;
  uploaded_at: string;
}

export const UploaderDashboard: React.FC = () => {
  const { token } = useAuth();
  const { t, language } = useLanguage();

  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [isLoadingList, setIsLoadingList] = useState(false);

  // Upload Form State
  const [documentType, setDocumentType] = useState("RTC");
  const [ocrLanguage, setOcrLanguage] = useState("en");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Cadastral Map Modal State
  const [mapPreviewData, setMapPreviewData] = useState<CadastralMapData | null>(null);
  const [mapPreviewImageUrl, setMapPreviewImageUrl] = useState<string | null>(null);
  const [mapSelectedParcelIdx, setMapSelectedParcelIdx] = useState<number | null>(null);
  const [mapModalOpen, setMapModalOpen] = useState(false);

  const fetchAnalytics = async () => {
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE}/analytics/uploader`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setAnalytics(data);
      }
    } catch (err) {
      console.error("Failed to load analytics:", err);
    }
  };

  const fetchDocuments = async () => {
    if (!token) return;
    setIsLoadingList(true);
    try {
      const res = await fetch(`${API_BASE}/documents?page=1&page_size=50`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setDocuments(data.items || []);
      }
    } catch (err) {
      console.error("Failed to load documents:", err);
    } finally {
      setIsLoadingList(false);
    }
  };

  useEffect(() => {
    fetchAnalytics();
    fetchDocuments();
  }, [token]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setSelectedFile(e.target.files[0]);
      setUploadError(null);
      setUploadSuccess(null);
    }
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      setSelectedFile(e.dataTransfer.files[0]);
      setUploadError(null);
      setUploadSuccess(null);
    }
  };

  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
  };

  const handleUploadSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setUploadError(language === "en" ? "Please select a file to upload." : "ದಯವಿಟ್ಟು ಅಪ್‌ಲೋಡ್ ಮಾಡಲು ಫೈಲ್ ಆಯ್ಕೆಮಾಡಿ.");
      return;
    }

    setIsUploading(true);
    setUploadError(null);
    setUploadSuccess(null);

    const formData = new FormData();
    formData.append("file", selectedFile);
    formData.append("document_type", documentType);
    formData.append("ocr_language", ocrLanguage);

    try {
      const res = await fetch(`${API_BASE}/documents/upload`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
        },
        body: formData,
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        const detail = errData.detail;
        if (typeof detail === "object" && detail !== null) {
          const msg = language === "ka" ? detail.message_ka || detail.message_en : detail.message_en;
          setUploadError(msg || "File validation failed.");
        } else {
          setUploadError(detail || "Upload rejected.");
        }
        return;
      }

      setUploadSuccess(t.uploadSuccess);
      setSelectedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      
      // Refresh metrics and history table
      fetchAnalytics();
      fetchDocuments();
    } catch (err: any) {
      setUploadError(err.message || t.errorServer);
    } finally {
      setIsUploading(false);
    }
  };

  const handleDownloadFile = async (docId: string, filename: string) => {
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE}/documents/${docId}/file`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        alert("Failed to retrieve file from secure storage.");
        return;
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
    } catch (err) {
      alert("Error downloading document.");
    }
  };

  const handleOpenMapPreview = async (docId: string) => {
    if (!token) return;
    try {
      const [mapRes, imgRes] = await Promise.all([
        fetch(`${API_BASE}/cadastral/documents/${docId}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE}/documents/${docId}/file`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
      ]);
      if (!mapRes.ok) {
        alert("Cadastral map extraction is not ready yet.");
        return;
      }
      const mapJson: CadastralMapData = await mapRes.json();
      setMapPreviewData(mapJson);
      setMapSelectedParcelIdx(mapJson.parcels?.[0]?.parcel_index ?? null);
      if (imgRes.ok) {
        const blob = await imgRes.blob();
        if (mapPreviewImageUrl) URL.revokeObjectURL(mapPreviewImageUrl);
        setMapPreviewImageUrl(URL.createObjectURL(blob));
      }
      setMapModalOpen(true);
    } catch {
      alert("Failed to load cadastral map preview.");
    }
  };

  const formatFileSize = (bytes: number): string => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  };

  const formatDateTime = (isoString: string): string => {
    try {
      const d = new Date(isoString);
      return d.toLocaleString("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      });
    } catch {
      return isoString;
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-8 py-6 space-y-6">
      {/* Page Header */}
      <div className="bg-white border border-bhoomi-border p-6 shadow-sm">
        <h2 className="text-xl font-bold text-bhoomi-dark">
          {t.uploaderDashboardTitle}
        </h2>
        <p className="text-xs text-bhoomi-secondary font-medium mt-1">
          {t.uploaderDashboardSubtitle}
        </p>
      </div>

      {/* Analytics Metric Cards (All 8 Section 2 Metrics) */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {/* Total Uploaded */}
        <div className="bg-white border border-bhoomi-border p-3.5 shadow-sm">
          <div className="flex items-center justify-between text-gray-500 mb-1">
            <span className="text-[11px] font-semibold uppercase">{t.metricTotalUploads}</span>
            <Layers className="w-3.5 h-3.5 text-bhoomi-primary" />
          </div>
          <div className="text-xl font-bold text-bhoomi-dark">
            {analytics?.total_uploaded ?? 0}
          </div>
          <div className="text-[10px] text-gray-500 mt-0.5">Live DB record count</div>
        </div>

        {/* Uploaded Today */}
        <div className="bg-white border border-bhoomi-border p-3.5 shadow-sm">
          <div className="flex items-center justify-between text-gray-500 mb-1">
            <span className="text-[11px] font-semibold uppercase">{t.metricToday}</span>
            <Calendar className="w-3.5 h-3.5 text-bhoomi-secondary" />
          </div>
          <div className="text-xl font-bold text-bhoomi-secondary">
            {analytics?.uploaded_today ?? 0}
          </div>
          <div className="text-[10px] text-gray-500 mt-0.5">Since 00:00 UTC today</div>
        </div>

        {/* Uploaded This Week */}
        <div className="bg-white border border-bhoomi-border p-3.5 shadow-sm">
          <div className="flex items-center justify-between text-gray-500 mb-1">
            <span className="text-[11px] font-semibold uppercase">{t.metricThisWeek}</span>
            <Calendar className="w-3.5 h-3.5 text-bhoomi-primary" />
          </div>
          <div className="text-xl font-bold text-bhoomi-primary">
            {analytics?.uploaded_this_week ?? 0}
          </div>
          <div className="text-[10px] text-gray-500 mt-0.5">Current calendar week</div>
        </div>

        {/* Uploaded This Month */}
        <div className="bg-white border border-bhoomi-border p-3.5 shadow-sm">
          <div className="flex items-center justify-between text-gray-500 mb-1">
            <span className="text-[11px] font-semibold uppercase">{t.metricThisMonth}</span>
            <Calendar className="w-3.5 h-3.5 text-bhoomi-dark" />
          </div>
          <div className="text-xl font-bold text-bhoomi-dark">
            {analytics?.uploaded_this_month ?? 0}
          </div>
          <div className="text-[10px] text-gray-500 mt-0.5">Current calendar month</div>
        </div>

        {/* Successfully Processed */}
        <div className="bg-white border border-bhoomi-border p-3.5 shadow-sm">
          <div className="flex items-center justify-between text-gray-500 mb-1">
            <span className="text-[11px] font-semibold uppercase">{t.metricSuccess}</span>
            <FileCheck className="w-3.5 h-3.5 text-green-600" />
          </div>
          <div className="text-xl font-bold text-green-700">
            {analytics?.successfully_processed ?? 0}
          </div>
          <div className="text-[10px] text-gray-500 mt-0.5">Verified / Extracted</div>
        </div>

        {/* Currently Processing */}
        <div className="bg-white border border-bhoomi-border p-3.5 shadow-sm">
          <div className="flex items-center justify-between text-gray-500 mb-1">
            <span className="text-[11px] font-semibold uppercase">{t.metricProcessing}</span>
            <RefreshCw className="w-3.5 h-3.5 text-blue-600" />
          </div>
          <div className="text-xl font-bold text-blue-700">
            {analytics?.currently_processing ?? 0}
          </div>
          <div className="text-[10px] text-gray-500 mt-0.5">Validating / OCR running</div>
        </div>

        {/* Pending OCR */}
        <div className="bg-white border border-bhoomi-border p-3.5 shadow-sm">
          <div className="flex items-center justify-between text-gray-500 mb-1">
            <span className="text-[11px] font-semibold uppercase">{t.metricPendingOCR}</span>
            <RefreshCw className="w-3.5 h-3.5 text-amber-600" />
          </div>
          <div className="text-xl font-bold text-amber-700">
            {analytics?.pending_ocr ?? 0}
          </div>
          <div className="text-[10px] text-gray-500 mt-0.5">In background job queue</div>
        </div>

        {/* Failed Uploads */}
        <div className="bg-white border border-bhoomi-border p-3.5 shadow-sm">
          <div className="flex items-center justify-between text-gray-500 mb-1">
            <span className="text-[11px] font-semibold uppercase">{t.metricFailed}</span>
            <AlertCircle className="w-3.5 h-3.5 text-red-600" />
          </div>
          <div className="text-xl font-bold text-red-700">
            {analytics?.failed_uploads ?? 0}
          </div>
          <div className="text-[10px] text-gray-500 mt-0.5">Failed / Reupload needed</div>
        </div>
      </div>

      {/* Upload Component */}
      <div className="bg-white border border-bhoomi-border p-6 shadow-sm">
        <h3 className="text-base font-bold text-bhoomi-dark mb-1 flex items-center space-x-2">
          <UploadCloud className="w-5 h-5 text-bhoomi-primary" />
          <span>{t.uploadCardTitle}</span>
        </h3>
        <p className="text-xs text-gray-600 mb-4">
          {t.uploadCardSubtitle}
        </p>

        {uploadSuccess && (
          <div className="mb-4 bg-green-50 border-l-4 border-green-600 p-3 flex items-start space-x-2 text-xs text-green-800">
            <CheckCircle2 className="w-4 h-4 flex-shrink-0 mt-0.5 text-green-600" />
            <span>{uploadSuccess}</span>
          </div>
        )}

        {uploadError && (
          <div className="mb-4 bg-red-50 border-l-4 border-red-600 p-3 flex items-start space-x-2 text-xs text-red-800">
            <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5 text-red-600" />
            <span>{uploadError}</span>
          </div>
        )}

        <form onSubmit={handleUploadSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-bhoomi-dark mb-1">
              {t.documentTypeLabel}
            </label>
            <select
              value={documentType}
              onChange={(e) => setDocumentType(e.target.value)}
              className="w-full sm:w-80 text-sm px-3 py-2 border border-gray-300 bg-gray-50 text-gray-900 rounded-none focus:outline-none focus:border-bhoomi-primary"
            >
              <option value="RTC">{t.documentTypeOptionRTC}</option>
              <option value="CADASTRAL_MAP">{t.documentTypeOptionCadastral}</option>
              <option value="AGREEMENT_OF_SALE">{t.documentTypeOptionAgreement}</option>
              <option value="AUTO">{t.documentTypeOptionAuto}</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-bhoomi-dark mb-1">
              {t.ocrLanguageLabel}
            </label>
            <select
              value={ocrLanguage}
              onChange={(e) => setOcrLanguage(e.target.value)}
              className="w-full sm:w-80 text-sm px-3 py-2 border border-gray-300 bg-gray-50 text-gray-900 rounded-none focus:outline-none focus:border-bhoomi-primary"
            >
              <option value="en">{t.ocrLanguageOptionEn}</option>
              <option value="ka">{t.ocrLanguageOptionKa}</option>
              <option value="ka+en">{t.ocrLanguageOptionMixed}</option>
            </select>
          </div>

          <div
            onDrop={handleDrop}
            onDragOver={handleDragOver}
            className="border-2 border-dashed border-bhoomi-border p-6 text-center hover:bg-bhoomi-bg/30 transition cursor-pointer"
            onClick={() => fileInputRef.current?.click()}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".jpg,.jpeg,.png,.pdf"
              onChange={handleFileChange}
              className="hidden"
            />
            <FileText className="w-8 h-8 text-bhoomi-primary mx-auto mb-2" />
            <p className="text-xs font-semibold text-bhoomi-dark">
              {t.dragDropText}
            </p>
            <p className="text-[11px] text-gray-500 mt-1">
              {t.fileSupportHint}
            </p>

            {selectedFile && (
              <div className="mt-3 inline-block bg-bhoomi-bg border border-bhoomi-border px-3 py-1 text-xs text-bhoomi-dark font-medium">
                {t.selectedFile}: <span className="font-bold">{selectedFile.name}</span> ({formatFileSize(selectedFile.size)})
              </div>
            )}
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={isUploading || !selectedFile}
              className="bg-bhoomi-primary hover:bg-bhoomi-secondary text-white text-xs font-semibold uppercase tracking-wider px-6 py-2.5 transition flex items-center space-x-2 disabled:opacity-50 shadow-sm"
            >
              {isUploading ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  <span>{t.uploadingButton}</span>
                </>
              ) : (
                <>
                  <UploadCloud className="w-4 h-4" />
                  <span>{t.uploadButton}</span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>

      {/* Document History Table */}
      <div className="bg-white border border-bhoomi-border p-6 shadow-sm">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-base font-bold text-bhoomi-dark">
            {t.historyTitle}
          </h3>
          <button
            onClick={() => {
              fetchAnalytics();
              fetchDocuments();
            }}
            disabled={isLoadingList}
            className="flex items-center space-x-1 text-xs text-bhoomi-primary hover:text-bhoomi-secondary font-semibold"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoadingList ? "animate-spin" : ""}`} />
            <span>{t.refreshList}</span>
          </button>
        </div>

        {documents.length === 0 ? (
          <div className="text-center py-12 text-gray-500 border border-gray-100">
            <FileText className="w-8 h-8 mx-auto text-gray-300 mb-2" />
            <p className="text-xs">{t.emptyHistory}</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border border-gray-200">
              <thead className="bg-bhoomi-bg/60 text-bhoomi-dark uppercase font-bold border-b border-gray-200">
                <tr>
                  <th className="py-2.5 px-3 border-r border-gray-200">{t.colDocId}</th>
                  <th className="py-2.5 px-3 border-r border-gray-200">{t.colFilename}</th>
                  <th className="py-2.5 px-3 border-r border-gray-200">{t.colUploadDate}</th>
                  <th className="py-2.5 px-3 border-r border-gray-200">{t.colSize}</th>
                  <th className="py-2.5 px-3 border-r border-gray-200">{t.colProcessingStatus}</th>
                  <th className="py-2.5 px-3 border-r border-gray-200">{t.colVerificationStatus}</th>
                  <th className="py-2.5 px-3 text-center">{t.colActions}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200 bg-white">
                {documents.map((doc) => (
                  <tr key={doc.id} className="hover:bg-gray-50 transition">
                    <td className="py-2.5 px-3 font-mono text-gray-600 border-r border-gray-200">
                      {doc.id.substring(0, 8)}...
                    </td>
                    <td className="py-2.5 px-3 font-medium text-bhoomi-dark border-r border-gray-200">
                      <div>{doc.original_filename}</div>
                      <span className="inline-block mt-0.5 text-[10px] font-semibold px-1.5 py-0.2 bg-bhoomi-bg border border-bhoomi-border text-bhoomi-dark">
                        {doc.document_type}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-gray-600 border-r border-gray-200">
                      {formatDateTime(doc.uploaded_at)}
                    </td>
                    <td className="py-2.5 px-3 text-gray-600 border-r border-gray-200">
                      {formatFileSize(doc.file_size)}
                    </td>
                    <td className="py-2.5 px-3 border-r border-gray-200">
                      <StatusBadge status={doc.processing_status} />
                    </td>
                    <td className="py-2.5 px-3 border-r border-gray-200">
                      <StatusBadge status={doc.verification_status} />
                    </td>
                    <td className="py-2.5 px-3 text-center space-x-2">
                      <button
                        onClick={() => handleDownloadFile(doc.id, doc.original_filename)}
                        className="inline-flex items-center space-x-1 text-bhoomi-primary hover:text-bhoomi-secondary font-semibold"
                        title="Download Document"
                      >
                        <Download className="w-3.5 h-3.5" />
                        <span>{t.btnViewFile}</span>
                      </button>
                      {doc.document_type === "CADASTRAL_MAP" &&
                        ["EXTRACTION_COMPLETED", "PENDING_VERIFICATION", "UNDER_VERIFICATION", "VERIFIED"].includes(doc.processing_status) && (
                          <button
                            onClick={() => handleOpenMapPreview(doc.id)}
                            className="inline-flex items-center space-x-1 text-bhoomi-secondary hover:text-bhoomi-dark font-semibold border border-bhoomi-border px-2 py-0.5 bg-bhoomi-bg"
                          >
                            <MapIcon className="w-3.5 h-3.5" />
                            <span>{t.btnViewMap}</span>
                          </button>
                        )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Interactive Cadastral Map Preview Modal */}
      {mapModalOpen && mapPreviewData && (
        <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4">
          <div className="bg-white border border-bhoomi-border w-full max-w-6xl h-[85vh] flex flex-col shadow-lg">
            <div className="px-4 py-3 border-b border-bhoomi-border bg-bhoomi-bg/40 flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-bhoomi-dark">
                  Cadastral Map — {mapPreviewData.village || "Village Unknown"} ({mapPreviewData.parcel_count} Parcels)
                </h3>
                <p className="text-[11px] text-gray-600">
                  OCR: {((mapPreviewData.ocr_confidence || 0) * 100).toFixed(0)}% | Geometry:{" "}
                  {((mapPreviewData.geometry_confidence || 0) * 100).toFixed(0)}% | Boundaries:{" "}
                  {mapPreviewData.boundary_extraction_status}
                </p>
              </div>
              <button
                onClick={() => setMapModalOpen(false)}
                className="p-1 text-gray-600 hover:text-gray-900 border border-gray-300 bg-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 min-h-0 flex divide-x divide-gray-200">
              <div className="w-2/3 h-full">
                <CadastralMapViewer
                  imageUrl={mapPreviewImageUrl}
                  cadastralMap={mapPreviewData}
                  selectedParcelIndex={mapSelectedParcelIdx}
                  onSelectParcel={setMapSelectedParcelIdx}
                />
              </div>
              <div className="w-1/3 p-4 overflow-y-auto space-y-3 text-xs">
                <div className="border border-gray-200 p-2.5 bg-gray-50 space-y-1">
                  <div className="font-bold text-bhoomi-dark">Map Metadata</div>
                  <div>District: {mapPreviewData.district || "—"} | Taluk: {mapPreviewData.taluk || "—"}</div>
                  <div>Hobli: {mapPreviewData.hobli || "—"} | Village: {mapPreviewData.village || "—"}</div>
                  <div>Scale: {mapPreviewData.scale_text || "—"} | North: {mapPreviewData.north_arrow_detected ? "Detected" : "Not detected"}</div>
                </div>
                <div className="font-bold text-bhoomi-dark">Extracted Parcels</div>
                {mapPreviewData.parcels.map((p) => (
                  <div
                    key={p.parcel_index}
                    onClick={() => setMapSelectedParcelIdx(p.parcel_index)}
                    className={`p-2 border cursor-pointer ${
                      mapSelectedParcelIdx === p.parcel_index
                        ? "border-bhoomi-primary bg-bhoomi-bg/50"
                        : "border-gray-200 hover:bg-gray-50"
                    }`}
                  >
                    <div className="flex justify-between font-bold">
                      <span>Parcel #{p.parcel_index}: Sy. {p.survey_number || "?"}{p.hissa_number ? `/${p.hissa_number}` : ""}</span>
                      <span>{p.is_valid_geometry ? "Valid" : "Review"}</span>
                    </div>
                    <div className="text-[11px] text-gray-600">
                      Area: {p.area_text || "—"} | OCR {(p.ocr_confidence * 100).toFixed(0)}% | Geom {(p.geometry_confidence * 100).toFixed(0)}%
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
