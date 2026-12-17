import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import { BRAND } from "../config/brand";
import { Eye, EyeOff } from "lucide-react";

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const { t, toggleLanguage, language } = useLanguage();
  const navigate = useNavigate();

  const [employeeId, setEmployeeId] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!employeeId.trim() || !password.trim()) {
      setError(t.errorRequired);
      return;
    }

    setIsSubmitting(true);
    try {
      const profile = await login(employeeId.trim(), password);
      if (profile.role === "UPLOADER") {
        navigate("/uploader");
      } else if (profile.role === "VERIFIER") {
        navigate("/verifier");
      } else if (profile.role === "ADMIN") {
        navigate("/admin/dashboard");
      } else {
        navigate("/");
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "";
      if (msg.includes("suspended")) {
        setError(t.errorSuspended);
      } else if (msg.includes("Invalid")) {
        setError(t.errorInvalid);
      } else {
        setError(msg || t.errorServer);
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className={`min-h-screen w-full bg-brand-surface text-brand-900 flex flex-col overflow-x-hidden ${
        language === "ka" ? "font-kannada" : "font-sans"
      }`}
    >
      {/* Header row with ONLY the language toggle at the right */}
      <header className="w-full max-w-[1200px] mx-auto px-6 sm:px-8 pt-5 sm:pt-6 flex justify-end">
        <button
          type="button"
          onClick={toggleLanguage}
          className="text-sm font-medium text-brand-900 hover:underline decoration-brand-500 decoration-2 underline-offset-4 px-1 py-1 rounded-[4px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
        >
          {t.languageToggle}
        </button>
      </header>

      {/* Main area: card centred horizontally and slightly above vertical centre */}
      <main className="flex-1 flex flex-col items-center justify-center px-5 pb-14 pt-2">
        <div className="w-full max-w-[420px]">
          <div className="bg-white border border-brand-border border-t-[3px] border-t-brand-700 rounded-[8px] shadow-[0_1px_2px_rgba(6,59,0,0.04),0_8px_24px_rgba(6,59,0,0.06)] p-7 sm:p-10">
            <img
              src={BRAND.logoSrc}
              alt={BRAND.name}
              className="w-[88px] sm:w-[104px] h-auto mx-auto mb-5 select-none block"
            />

            <div className="w-8 h-[3px] bg-brand-300 mx-auto mb-3.5" aria-hidden="true" />

            <h1 className="text-[28px] leading-[1.2] font-semibold text-brand-900 text-center tracking-tight">
              {t.loginTitle}
            </h1>

            <p className="text-sm text-brand-muted text-center mt-2 mb-7 leading-relaxed">
              {t.loginDescription}
            </p>

            <form onSubmit={handleSubmit} className="space-y-4 text-left" noValidate>
              <div>
                <label
                  htmlFor="employee-id"
                  className="block text-[14px] font-medium text-brand-900 mb-1.5"
                >
                  {t.employeeIdLabel}
                </label>
                <input
                  id="employee-id"
                  name="employeeId"
                  type="text"
                  autoComplete="username"
                  value={employeeId}
                  onChange={(e) => setEmployeeId(e.target.value)}
                  placeholder={t.employeeIdPlaceholder}
                  className="terra-login-input w-full h-[44px] px-3.5 bg-white text-brand-900 text-sm placeholder:text-brand-muted/75 border border-brand-border rounded-[6px] focus:outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-500 disabled:opacity-60"
                  disabled={isSubmitting}
                  autoFocus
                />
              </div>

              <div>
                <label
                  htmlFor="password"
                  className="block text-[14px] font-medium text-brand-900 mb-1.5"
                >
                  {t.passwordLabel}
                </label>
                <div className="relative">
                  <input
                    id="password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={t.passwordPlaceholder}
                    className="terra-login-input w-full h-[44px] pl-3.5 pr-10 bg-white text-brand-900 text-sm placeholder:text-brand-muted/75 border border-brand-border rounded-[6px] focus:outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-500 disabled:opacity-60"
                    disabled={isSubmitting}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? t.hidePassword : t.showPassword}
                    className="absolute inset-y-0 right-0 px-3 flex items-center text-brand-muted hover:text-brand-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 rounded-r-[6px]"
                    disabled={isSubmitting}
                  >
                    {showPassword ? (
                      <EyeOff className="w-4 h-4" />
                    ) : (
                      <Eye className="w-4 h-4" />
                    )}
                  </button>
                </div>
              </div>

              {error && (
                <div
                  role="alert"
                  className="border-l-2 border-red-800 pl-3 py-1 text-sm text-red-800 bg-white leading-snug"
                >
                  {error}
                </div>
              )}

              <div className="pt-1">
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="w-full h-[46px] bg-brand-700 hover:bg-brand-900 text-white font-medium text-sm px-4 rounded-[6px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-brand-500 disabled:opacity-60"
                >
                  {isSubmitting ? t.signingIn : t.signInButton}
                </button>
              </div>
            </form>

            <p className="mt-5 text-center text-xs text-brand-muted leading-relaxed">
              {t.contactAdmin}
            </p>
          </div>

          <p className="mt-5 text-center text-xs text-brand-muted leading-relaxed">
            {t.securityNotice}
          </p>
        </div>
      </main>

      <footer className="pb-5 px-6 text-center text-xs text-brand-muted">
        {t.copyrightNotice}
      </footer>
    </div>
  );
};
