import React, { useState } from "react";
import { NavLink } from "react-router-dom";
import { useLanguage } from "../i18n/LanguageContext";
import { useAuth } from "../context/AuthContext";
import { BRAND } from "../config/brand";
import { Menu, X } from "lucide-react";

export const Header: React.FC = () => {
  const { t, toggleLanguage } = useLanguage();
  const { employee, logout } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const isVerifier = employee?.role === "VERIFIER";
  const isAdmin = employee?.role === "ADMIN";
  const homeTo = isAdmin
    ? "/admin/dashboard"
    : isVerifier
      ? "/verifier/documents"
      : "/uploader/upload";
  const roleLabel = isAdmin
    ? t.adminRoleLabel
    : isVerifier
      ? t.verifierRoleLabel
      : t.uploaderRoleLabel;
  const navItems = isAdmin
    ? [{ to: "/admin/dashboard", label: t.navAdminDashboard }]
    : isVerifier
      ? [
          { to: "/verifier/documents", label: t.navVerifierQueue },
          { to: "/verifier/dashboard", label: t.navDashboard },
          { to: "/verifier/history", label: t.navHistory },
        ]
      : [
          { to: "/uploader/upload", label: t.navUpload },
          { to: "/uploader/dashboard", label: t.navDashboard },
          { to: "/uploader/history", label: t.navHistory },
        ];

  return (
    <header className="bg-white border-b border-brand-border">
      <div className="max-w-[1240px] mx-auto px-4 sm:px-8 h-[68px] flex items-center gap-4 sm:gap-10">
        <NavLink
          to={homeTo}
          className="shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 rounded-[4px]"
        >
          <img
            src={BRAND.logoSrc}
            alt={BRAND.name}
            className="h-9 sm:h-[44px] w-auto block select-none"
          />
        </NavLink>

        {/* Desktop links */}
        {employee && (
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
        )}

        {/* Right controls */}
        <div className="ml-auto flex items-center gap-3 sm:gap-5">
          <button
            type="button"
            onClick={toggleLanguage}
            className="text-sm font-semibold text-brand-900 hover:underline decoration-brand-500 decoration-2 underline-offset-4 px-1.5 py-1 rounded-[4px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
          >
            {t.languageToggle}
          </button>

          {employee && (
            <>
              <div className="hidden sm:block text-right leading-[1.3]">
                <div className="text-sm font-semibold text-brand-900">
                  {employee.full_name}
                </div>
                <div className="text-xs text-brand-muted">{roleLabel}</div>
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
            </>
          )}
        </div>
      </div>

      {/* Mobile navigation drawer */}
      {employee && mobileMenuOpen && (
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
              <div className="text-brand-muted">{roleLabel}</div>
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
};
