import { useEffect, useState } from "react";
import MainLayout from "./layout/MainLayout";
import AppRoutes from "./routes/AppRoutes";
import AuthPage from "./features/auth/AuthPage";
import LogoutConfirmModal from "./shared/components/modal/LogoutConfirmModal";
import { logoutDriver } from "./services/authApi";

const JWT_SESSION_TTL_MS = 12 * 60 * 60 * 1000; // 12 hours default JWT TTL

export default function App() {
  const [isAuthenticated, setIsAuthenticated] = useState(() => {
    // Clear legacy permanent localStorage auth so opening a fresh link always starts at Sign In
    localStorage.removeItem("fcaj_auth");
    localStorage.removeItem("fcaj_user");
    localStorage.removeItem("fcaj_active_tab");
    return sessionStorage.getItem("fcaj_session_auth_v2") === "true";
  });

  const [currentUser, setCurrentUser] = useState(() => {
    try {
      const saved = sessionStorage.getItem("fcaj_session_user_v2");
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });

  const [authMode, setAuthModeState] = useState(() => {
    return sessionStorage.getItem("fcaj_session_auth_mode_v2") || "login";
  });

  const [activeTab, setActiveTabState] = useState(() => {
    return sessionStorage.getItem("fcaj_session_active_tab_v2") || "dashboard";
  });

  const [isLogoutModalOpen, setIsLogoutModalOpen] = useState(false);
  const [jwtExpiredWarning, setJwtExpiredWarning] = useState(false);

  // AWS-05: Monitor JWT token expiration & auto-warn/refresh when token expires
  useEffect(() => {
    if (!isAuthenticated) {
      setJwtExpiredWarning(false);
      return undefined;
    }
    if (!localStorage.getItem("fcaj_jwt_expires_at")) {
      localStorage.setItem(
        "fcaj_jwt_expires_at",
        String(Date.now() + JWT_SESSION_TTL_MS)
      );
    }
    const checkJwtExpiry = () => {
      const expRaw = localStorage.getItem("fcaj_jwt_expires_at");
      const tokenRaw = localStorage.getItem("fcaj_jwt_token") || "";
      const expMs = expRaw ? Number(expRaw) : Date.now() + JWT_SESSION_TTL_MS;
      if (
        (Number.isFinite(expMs) && Date.now() >= expMs) ||
        tokenRaw === "expired"
      ) {
        setJwtExpiredWarning(true);
      }
    };
    checkJwtExpiry();
    const timer = window.setInterval(checkJwtExpiry, 3000);
    window.addEventListener("storage", checkJwtExpiry);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("storage", checkJwtExpiry);
    };
  }, [isAuthenticated]);

  const handleRefreshJwtSession = () => {
    const uname = currentUser?.username || "driver";
    const refreshedToken = `fcaj_jwt_${uname}_${Date.now()}`;
    localStorage.setItem("fcaj_jwt_token", refreshedToken);
    localStorage.setItem(
      "fcaj_jwt_expires_at",
      String(Date.now() + JWT_SESSION_TTL_MS)
    );
    setJwtExpiredWarning(false);
  };

  const setActiveTab = (tab) => {
    setActiveTabState(tab);
    sessionStorage.setItem("fcaj_session_active_tab_v2", tab);
  };

  const setAuthMode = (mode) => {
    setAuthModeState(mode);
    sessionStorage.setItem("fcaj_session_auth_mode_v2", mode);
  };

  const handleRequestLogout = () => {
    setIsLogoutModalOpen(true);
  };

  const handleConfirmLogout = () => {
    logoutDriver();
    localStorage.removeItem("fcaj_auth");
    localStorage.removeItem("fcaj_user");
    localStorage.removeItem("fcaj_active_tab");
    localStorage.removeItem("fcaj_auth_mode");
    localStorage.removeItem("fcaj_jwt_token");
    localStorage.removeItem("fcaj_jwt_expires_at");
    localStorage.removeItem("fcaj_camera_active");
    sessionStorage.removeItem("fcaj_session_auth");
    sessionStorage.removeItem("fcaj_session_user");
    sessionStorage.removeItem("fcaj_session_auth_v2");
    sessionStorage.removeItem("fcaj_session_user_v2");
    sessionStorage.removeItem("fcaj_session_active_tab_v2");
    sessionStorage.removeItem("fcaj_session_auth_mode_v2");
    setIsLogoutModalOpen(false);
    setJwtExpiredWarning(false);
    setIsAuthenticated(false);
    setCurrentUser(null);
    setAuthModeState("login");
    setActiveTabState("dashboard");
  };

  const handleCancelLogout = () => {
    setIsLogoutModalOpen(false);
  };

  const handleLoginSuccess = (user, token) => {
    const jwtToken = token || `fcaj_jwt_${user?.username || "driver"}_${Date.now()}`;
    localStorage.setItem("fcaj_jwt_token", jwtToken);
    localStorage.setItem("fcaj_jwt_expires_at", String(Date.now() + JWT_SESSION_TTL_MS));
    sessionStorage.setItem("fcaj_session_auth_v2", "true");
    sessionStorage.setItem("fcaj_session_user_v2", JSON.stringify(user));
    sessionStorage.setItem("fcaj_session_active_tab_v2", "dashboard");
    setJwtExpiredWarning(false);
    setCurrentUser(user);
    setIsAuthenticated(true);
    setActiveTabState("dashboard");
  };

  const handleUpdateCurrentUser = (updatedUser) => {
    const merged = { ...currentUser, ...updatedUser };
    setCurrentUser(merged);
    sessionStorage.setItem("fcaj_session_user_v2", JSON.stringify(merged));
  };

  if (!isAuthenticated) {
    return (
      <AuthPage
        mode={authMode}
        onModeChange={setAuthMode}
        onLoginSuccess={handleLoginSuccess}
      />
    );
  }

  return (
    <>
      {jwtExpiredWarning && (
        <div
          role="alert"
          style={{
            position: "fixed",
            top: "14px",
            left: "50%",
            transform: "translateX(-50%)",
            zIndex: 9999,
            background: "#1e1b4b",
            border: "1px solid #f59e0b",
            borderRadius: "10px",
            padding: "12px 18px",
            color: "#fef3c7",
            boxShadow: "0 10px 30px rgba(0,0,0,0.65)",
            display: "flex",
            alignItems: "center",
            gap: "14px",
            fontSize: "13px",
          }}
        >
          <span>
            <strong>AWS-05 JWT Session Expired:</strong> Your authentication token has expired. Refresh session token to continue or sign in again.
          </span>
          <button
            type="button"
            onClick={handleRefreshJwtSession}
            style={{
              background: "#0284c7",
              color: "#fff",
              border: "none",
              borderRadius: "6px",
              padding: "6px 12px",
              cursor: "pointer",
              fontWeight: 600,
            }}
          >
            Refresh Token
          </button>
          <button
            type="button"
            onClick={handleConfirmLogout}
            style={{
              background: "#dc2626",
              color: "#fff",
              border: "none",
              borderRadius: "6px",
              padding: "6px 12px",
              cursor: "pointer",
              fontWeight: 600,
            }}
          >
            Sign Out
          </button>
        </div>
      )}

      <MainLayout
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        onLogout={handleRequestLogout}
        currentUser={currentUser}
      >
        <AppRoutes
          activeTab={activeTab}
          onNavigate={setActiveTab}
          currentUser={currentUser}
          onUpdateCurrentUser={handleUpdateCurrentUser}
        />
      </MainLayout>

      <LogoutConfirmModal
        isOpen={isLogoutModalOpen}
        onCancel={handleCancelLogout}
        onConfirm={handleConfirmLogout}
      />
    </>
  );
}
