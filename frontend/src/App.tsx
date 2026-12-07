import React from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { LanguageProvider, useLanguage } from "./i18n/LanguageContext";
import { Header } from "./components/Header";
import { LoginPage } from "./pages/LoginPage";
import { UploaderUploadPage } from "./pages/UploaderUploadPage";
import { UploaderDashboardPage } from "./pages/UploaderDashboardPage";
import { UploaderHistoryPage } from "./pages/UploaderHistoryPage";
import { VerifierDashboard } from "./pages/VerifierDashboard";
import { VerificationWorkspace } from "./pages/VerificationWorkspace";

const ProtectedRoute: React.FC<{
  allowedRole: "UPLOADER" | "VERIFIER";
  children: React.ReactNode;
}> = ({ allowedRole, children }) => {
  const { employee, isLoading } = useAuth();
  const { t } = useLanguage();

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-terra-bg text-terra-text font-medium text-sm">
        {t.authenticatingSession}
      </div>
    );
  }

  if (!employee) {
    return <Navigate to="/login" replace />;
  }

  if (employee.role !== allowedRole) {
    // Redirect to the appropriate landing page for their role
    return <Navigate to={employee.role === "UPLOADER" ? "/uploader/upload" : "/verifier"} replace />;
  }

  return <>{children}</>;
};

const RootRedirect: React.FC = () => {
  const { employee, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-terra-bg text-terra-text font-medium text-sm">
        Loading...
      </div>
    );
  }

  if (!employee) {
    return <Navigate to="/login" replace />;
  }

  return <Navigate to={employee.role === "UPLOADER" ? "/uploader/upload" : "/verifier"} replace />;
};

export const AppContent: React.FC = () => {
  const location = useLocation();
  const isLoginPage = location.pathname === "/login";
  const isUploaderRoute = location.pathname.startsWith("/uploader");

  return (
    <div
      className={`min-h-screen flex flex-col font-sans ${
        isUploaderRoute ? "bg-brand-surface text-brand-900" : "bg-terra-bg text-terra-text"
      }`}
    >
      {!isLoginPage && <Header />}
      <main className="flex-1">
        <Routes>
          <Route path="/" element={<RootRedirect />} />
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/uploader"
            element={<Navigate to="/uploader/upload" replace />}
          />
          <Route
            path="/uploader/upload"
            element={
              <ProtectedRoute allowedRole="UPLOADER">
                <UploaderUploadPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/uploader/dashboard"
            element={
              <ProtectedRoute allowedRole="UPLOADER">
                <UploaderDashboardPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/uploader/history"
            element={
              <ProtectedRoute allowedRole="UPLOADER">
                <UploaderHistoryPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/verifier"
            element={
              <ProtectedRoute allowedRole="VERIFIER">
                <VerifierDashboard />
              </ProtectedRoute>
            }
          />
          <Route
            path="/verifier/workspace/:documentId"
            element={
              <ProtectedRoute allowedRole="VERIFIER">
                <VerificationWorkspace />
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
};

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <LanguageProvider>
        <AuthProvider>
          <AppContent />
        </AuthProvider>
      </LanguageProvider>
    </BrowserRouter>
  );
};

export default App;
