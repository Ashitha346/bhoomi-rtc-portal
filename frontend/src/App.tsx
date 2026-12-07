import React from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { LanguageProvider, useLanguage } from "./i18n/LanguageContext";
import { Header } from "./components/Header";
import { LoginPage } from "./pages/LoginPage";
import { UploaderDashboard } from "./pages/UploaderDashboard";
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
    // Redirect to the appropriate dashboard for their role
    return <Navigate to={employee.role === "UPLOADER" ? "/uploader" : "/verifier"} replace />;
  }

  return <>{children}</>;
};

const RootRedirect: React.FC = () => {
  const { employee, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-bhoomi-bg text-bhoomi-dark font-medium text-sm">
        Loading...
      </div>
    );
  }

  if (!employee) {
    return <Navigate to="/login" replace />;
  }

  return <Navigate to={employee.role === "UPLOADER" ? "/uploader" : "/verifier"} replace />;
};

export const AppContent: React.FC = () => {
  const location = useLocation();
  const isLoginPage = location.pathname === "/login";

  return (
    <div className="min-h-screen bg-terra-bg text-terra-text flex flex-col font-sans">
      {!isLoginPage && <Header />}
      <main className="flex-1">
        <Routes>
          <Route path="/" element={<RootRedirect />} />
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/uploader"
            element={
              <ProtectedRoute allowedRole="UPLOADER">
                <UploaderDashboard />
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
