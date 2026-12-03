import React, { createContext, useContext, useState, useEffect } from "react";

export type Role = "UPLOADER" | "VERIFIER";

export interface EmployeeProfile {
  id: string;
  employee_id: string;
  full_name: string;
  role: Role;
  status: string;
}

interface AuthContextType {
  token: string | null;
  employee: EmployeeProfile | null;
  login: (employeeId: string, password: string) => Promise<EmployeeProfile>;
  logout: () => void;
  isLoading: boolean;
  role: Role | null;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const API_BASE = "http://127.0.0.1:8000/api/v1";

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem("bhoomi_token"));
  const [employee, setEmployee] = useState<EmployeeProfile | null>(() => {
    const saved = localStorage.getItem("bhoomi_employee");
    return saved ? JSON.parse(saved) : null;
  });
  const [isLoading, setIsLoading] = useState<boolean>(true);

  useEffect(() => {
    const verifyToken = async () => {
      if (!token) {
        setIsLoading(false);
        return;
      }

      try {
        const res = await fetch(`${API_BASE}/auth/me`, {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        });
        if (res.ok) {
          const data: EmployeeProfile = await res.json();
          setEmployee(data);
          localStorage.setItem("bhoomi_employee", JSON.stringify(data));
        } else {
          logout();
        }
      } catch (err) {
        console.error("Token verification error:", err);
      } finally {
        setIsLoading(false);
      }
    };

    verifyToken();
  }, [token]);

  const login = async (employee_id: string, password: string): Promise<EmployeeProfile> => {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ employee_id, password }),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Login failed" }));
      const msg = typeof err.detail === "string" ? err.detail : "Authentication failed";
      throw new Error(msg);
    }

    const data = await res.json();
    const accessToken = data.access_token;
    setToken(accessToken);
    localStorage.setItem("bhoomi_token", accessToken);

    // Fetch user profile
    const profileRes = await fetch(`${API_BASE}/auth/me`, {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    });

    if (!profileRes.ok) {
      throw new Error("Failed to fetch profile");
    }

    const profile: EmployeeProfile = await profileRes.json();
    setEmployee(profile);
    localStorage.setItem("bhoomi_employee", JSON.stringify(profile));
    return profile;
  };

  const logout = () => {
    setToken(null);
    setEmployee(null);
    localStorage.removeItem("bhoomi_token");
    localStorage.removeItem("bhoomi_employee");
  };

  return (
    <AuthContext.Provider
      value={{
        token,
        employee,
        login,
        logout,
        isLoading,
        role: employee?.role || null,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = (): AuthContextType => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
};
