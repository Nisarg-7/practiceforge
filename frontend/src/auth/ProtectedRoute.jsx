import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "./useAuth";

/**
 * Usage: <Route element={<ProtectedRoute />}> ... </Route>
 * Optional: <ProtectedRoute roles={["ADMIN"]} /> for role-only pages.
 * Security: this only improves the user experience. The API enforces every rule itself.
 */
export default function ProtectedRoute({ roles }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) return <p className="p-8 text-center text-gray-500">Loading…</p>;
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />;
  if (roles && !roles.includes(user.role)) return <Navigate to="/problems" replace />;
  return <Outlet />;
}