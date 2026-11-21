import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import { Shield, AlertCircle, ArrowRight } from "lucide-react";

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const { t } = useLanguage();
  const navigate = useNavigate();

  const [employeeId, setEmployeeId] = useState("");
  const [password, setPassword] = useState("");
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
      } else {
        navigate("/");
      }
    } catch (err: any) {
      if (err.message && err.message.includes("suspended")) {
        setError(t.errorSuspended);
      } else if (err.message && err.message.includes("Invalid")) {
        setError(t.errorInvalid);
      } else {
        setError(err.message || t.errorServer);
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-[calc(100vh-115px)] flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white border border-bhoomi-border shadow-sm rounded-none">
        {/* Top green accent strip */}
        <div className="h-1.5 bg-bhoomi-primary w-full" />

        <div className="p-6 sm:p-8">
          <div className="text-center mb-6">
            <div className="inline-flex items-center justify-center w-12 h-12 bg-bhoomi-bg rounded border border-bhoomi-border mb-3 text-bhoomi-primary">
              <Shield className="w-6 h-6" />
            </div>
            <h2 className="text-lg font-bold text-bhoomi-dark">
              {t.loginTitle}
            </h2>
            <p className="text-xs text-gray-600 mt-1">
              {t.loginDescription}
            </p>
          </div>

          {error && (
            <div className="mb-5 bg-red-50 border-l-4 border-red-600 p-3 flex items-start space-x-2 text-xs text-red-800">
              <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5 text-red-600" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-bhoomi-dark mb-1">
                {t.employeeIdLabel}
              </label>
              <div className="relative">
                <input
                  type="text"
                  value={employeeId}
                  onChange={(e) => setEmployeeId(e.target.value)}
                  placeholder={t.employeeIdPlaceholder}
                  className="w-full text-sm px-3 py-2 border border-gray-300 focus:outline-none focus:border-bhoomi-primary bg-white text-gray-900 rounded-none transition"
                  disabled={isSubmitting}
                  autoFocus
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-bhoomi-dark mb-1">
                {t.passwordLabel}
              </label>
              <div className="relative">
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={t.passwordPlaceholder}
                  className="w-full text-sm px-3 py-2 border border-gray-300 focus:outline-none focus:border-bhoomi-primary bg-white text-gray-900 rounded-none transition"
                  disabled={isSubmitting}
                />
              </div>
            </div>

            <div className="pt-2">
              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full bg-bhoomi-primary hover:bg-bhoomi-secondary text-white font-semibold text-xs tracking-wider uppercase py-2.5 px-4 transition flex items-center justify-center space-x-2 disabled:opacity-60 shadow-sm"
              >
                <span>{isSubmitting ? t.signingIn : t.signInButton}</span>
                {!isSubmitting && <ArrowRight className="w-4 h-4" />}
              </button>
            </div>
          </form>

          <div className="mt-8 pt-4 border-t border-gray-200 text-center">
            <p className="text-[11px] text-gray-500 leading-normal">
              {t.securityNotice}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
