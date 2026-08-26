import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";
import { PageLoading } from "./ui/States";

/** Guards every authenticated route. The backend remains the actual
 * authorization boundary regardless — this only prevents rendering
 * pages that would immediately fail with 401s, and sends the user
 * somewhere useful (back to where they were, after logging in). */
export function ProtectedRoute() {
  const { isAuthenticated, isInitializing } = useAuth();
  const location = useLocation();

  if (isInitializing) {
    return <PageLoading label="Checking your session..." />;
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  return <Outlet />;
}
