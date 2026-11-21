import React from "react";
import { useLanguage } from "../i18n/LanguageContext";
import { useAuth } from "../context/AuthContext";
import { Globe, LogOut, ShieldCheck, User } from "lucide-react";

export const Header: React.FC = () => {
  const { t, toggleLanguage, language } = useLanguage();
  const { employee, logout } = useAuth();

  return (
    <header className="bg-white border-b border-bhoomi-border shadow-sm">
      {/* Top administrative bar */}
      <div className="bg-bhoomi-primary text-white text-xs py-1 px-4 sm:px-8 flex justify-between items-center">
        <div className="flex items-center space-x-2">
          <ShieldCheck className="w-3.5 h-3.5 text-bhoomi-bg" />
          <span className="tracking-wide uppercase font-semibold">
            {t.govtOfKarnataka}
          </span>
        </div>
        <div className="flex items-center space-x-3">
          <span className="text-bhoomi-bg/80 hidden sm:inline">
            Official Land Records Division
          </span>
          <button
            onClick={toggleLanguage}
            className="flex items-center space-x-1 bg-bhoomi-secondary hover:bg-bhoomi-accent text-white px-2 py-0.5 rounded text-xs transition border border-white/20"
            title="Switch Language"
          >
            <Globe className="w-3 h-3" />
            <span className="font-medium">
              {language === "en" ? "ಕನ್ನಡ" : "English"}
            </span>
          </button>
        </div>
      </div>

      {/* Main navigation header */}
      <div className="max-w-7xl mx-auto px-4 sm:px-8 py-3 flex justify-between items-center">
        <div className="flex items-center space-x-3">
          <div className="w-10 h-10 rounded bg-bhoomi-primary text-white flex items-center justify-center font-bold text-lg border border-bhoomi-border shadow-sm">
            ಭೂ
          </div>
          <div>
            <h1 className="text-lg font-bold text-bhoomi-dark leading-tight">
              {t.govtOfKarnataka}
            </h1>
            <p className="text-xs text-bhoomi-secondary font-medium">
              {t.portalSubtitle}
            </p>
          </div>
        </div>

        {employee && (
          <div className="flex items-center space-x-4">
            <div className="text-right hidden sm:block">
              <div className="text-sm font-semibold text-bhoomi-dark flex items-center justify-end space-x-1">
                <User className="w-3.5 h-3.5 text-bhoomi-primary" />
                <span>{employee.full_name}</span>
              </div>
              <div className="text-xs text-bhoomi-accent font-medium">
                {employee.role === "UPLOADER" ? t.roleUploader : t.roleVerifier} ({employee.employee_id})
              </div>
            </div>

            <button
              onClick={logout}
              className="flex items-center space-x-1.5 text-xs font-medium text-red-700 bg-red-50 hover:bg-red-100 border border-red-200 px-3 py-1.5 rounded transition"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>{t.signOut}</span>
            </button>
          </div>
        )}
      </div>
    </header>
  );
};
