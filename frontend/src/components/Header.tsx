import React from "react";
import { useLanguage } from "../i18n/LanguageContext";
import { useAuth } from "../context/AuthContext";
import { BRAND } from "../config/brand";
import { LogOut, User } from "lucide-react";

export const Header: React.FC = () => {
  const { t, toggleLanguage } = useLanguage();
  const { employee, logout } = useAuth();

  return (
    <header className="bg-terra-surface border-b border-terra-border">
      <div className="max-w-7xl mx-auto px-4 sm:px-8 py-3 flex justify-between items-center">
        <div className="flex items-center space-x-3">
          <img
            src={BRAND.faviconSrc}
            alt={BRAND.name}
            className="w-9 h-9 object-contain select-none"
          />
          <div>
            <h1 className="text-base font-bold text-terra-text leading-tight">
              {t.brandName}
            </h1>
            <p className="text-xs text-terra-muted font-medium">
              {t.portalSubtitle}
            </p>
          </div>
        </div>

        <div className="flex items-center space-x-4">
          <button
            type="button"
            onClick={toggleLanguage}
            className="text-xs font-medium text-terra-primary hover:text-terra-text px-2 py-1 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-terra-supporting transition"
            title="Switch Language"
          >
            {t.languageToggle}
          </button>

          {employee && (
            <div className="flex items-center space-x-4">
              <div className="text-right hidden sm:block">
                <div className="text-sm font-semibold text-terra-text flex items-center justify-end space-x-1">
                  <User className="w-3.5 h-3.5 text-terra-primary" />
                  <span>{employee.full_name}</span>
                </div>
                <div className="text-xs text-terra-muted font-medium">
                  {employee.role === "UPLOADER" ? t.roleUploader : t.roleVerifier} ({employee.employee_id})
                </div>
              </div>

              <button
                onClick={logout}
                className="flex items-center space-x-1.5 text-xs font-medium text-red-700 bg-red-50 hover:bg-red-100 border border-red-200 px-3 py-1.5 rounded transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-500"
              >
                <LogOut className="w-3.5 h-3.5" />
                <span>{t.signOut}</span>
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
