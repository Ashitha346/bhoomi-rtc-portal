import React, { useState } from "react";
import { NavLink } from "react-router-dom";
import { useLanguage } from "../i18n/LanguageContext";
import { useAuth } from "../context/AuthContext";
import { BRAND } from "../config/brand";
import { LogOut, Menu, User, X } from "lucide-react";

export const Header: React.FC = () => {
  const { t, toggleLanguage } = useLanguage();
  const { employee, logout } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  // Dedicated Terra Uploader Navigation Bar
  if (employee?.role === "UPLOADER") {
    const navItems = [
      { to: "/uploader/upload", label: t.navUpload },
      { to: "/uploader/dashboard", label: t.navDashboard },
      { to: "/uploader/history", label: t.navHistory },
    ];

    return (
      <header className="bg-white border-b border-brand-border">
        <div className="max-w-[1240px] mx-auto px-4 sm:px-8 h-[68px] flex items-center gap-4 sm:gap-10">
          <NavLink
            to="/uploader/upload"
            className="shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 rounded-[4px]"
          >
            <img
              src={BRAND.logoSrc}
              alt={BRAND.name}
              className="h-9 sm:h-[44px] w-auto block select-none"
            />
          </NavLink>

          {/* Desktop links */}
          <nav aria-label="Primary" className="hidden md:flex items-center gap-7 h-full">
            {navItems.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `flex items-center h-full text-sm font-medium border-b-[3px] pt-[3px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${
                    isActive
                      ? "text-brand-900 border-brand-500"
                      : "text-brand-muted border-transparent hover:text-brand-900"
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>

          {/* Right controls */}
          <div className="ml-auto flex items-center gap-3 sm:gap-5">
            <button
              type="button"
              onClick={toggleLanguage}
              className="text-sm font-semibold text-brand-900 hover:underline decoration-brand-500 decoration-2 underline-offset-4 px-1.5 py-1 rounded-[4px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            >
              {t.languageToggle}
            </button>

            <div className="hidden sm:block text-right leading-[1.3]">
              <div className="text-sm font-semibold text-brand-900">
                {employee.full_name}
              </div>
              <div className="text-xs text-brand-muted">{t.uploaderRoleLabel}</div>
            </div>

            <button
              type="button"
              onClick={logout}
              className="hidden sm:inline-flex items-center border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-3.5 py-2 font-medium text-[13px] text-brand-900 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            >
              {t.signOutButton}
            </button>

            {/* Mobile menu toggle */}
            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              aria-label="Toggle navigation menu"
              aria-expanded={mobileMenuOpen}
              className="md:hidden p-2 rounded-[6px] border border-brand-border text-brand-900 hover:border-brand-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            >
              {mobileMenuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
            </button>
          </div>
        </div>

        {/* Mobile navigation drawer */}
        {mobileMenuOpen && (
          <div className="md:hidden border-t border-brand-border bg-white px-4 py-3 space-y-2">
            <nav aria-label="Mobile" className="flex flex-col space-y-1">
              {navItems.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    `px-3 py-2 rounded-[6px] text-sm font-medium ${
                      isActive
                        ? "bg-brand-surface text-brand-900 border-l-[3px] border-brand-500"
                        : "text-brand-muted hover:text-brand-900"
                    }`
                  }
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
            <div className="pt-2 border-t border-brand-border flex items-center justify-between">
              <div className="text-xs">
                <div className="font-semibold text-brand-900">{employee.full_name}</div>
                <div className="text-brand-muted">{t.uploaderRoleLabel}</div>
              </div>
              <button
                type="button"
                onClick={logout}
                className="border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-3 py-1.5 font-medium text-xs text-brand-900"
              >
                {t.signOutButton}
              </button>
            </div>
          </div>
        )}
      </header>
    );
  }

  // Verifier header (unchanged behavior and structure)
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
                  {employee.role === "VERIFIER" ? t.roleVerifier : t.roleUploader} ({employee.employee_id})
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
