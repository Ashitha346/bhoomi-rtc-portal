import React from "react";
import { useLanguage } from "../i18n/LanguageContext";

interface StatusBadgeProps {
  status: string;
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status }) => {
  const { t } = useLanguage();

  const getStatusText = (st: string) => {
    const key = `status${st}` as keyof typeof t;
    return t[key] || st;
  };

  const getStatusStyles = (st: string) => {
    switch (st) {
      case "VERIFIED":
      case "EXTRACTION_COMPLETED":
        return "bg-green-100 text-green-800 border-green-300";
      case "OCR_PROCESSING":
      case "VALIDATING":
        return "bg-blue-100 text-blue-800 border-blue-300";
      case "OCR_PENDING":
      case "PENDING_VERIFICATION":
      case "UPLOADED":
        return "bg-amber-100 text-amber-800 border-amber-300";
      case "UNDER_VERIFICATION":
        return "bg-purple-100 text-purple-800 border-purple-300";
      case "PROCESSING_FAILED":
      case "REUPLOAD_REQUIRED":
        return "bg-red-100 text-red-800 border-red-300";
      default:
        return "bg-gray-100 text-gray-800 border-gray-300";
    }
  };

  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 text-[11px] font-semibold border rounded-none tracking-wide ${getStatusStyles(
        status
      )}`}
    >
      {getStatusText(status)}
    </span>
  );
};
