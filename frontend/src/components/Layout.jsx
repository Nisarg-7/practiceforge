import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/useAuth";
import NotificationBell from "./NotificationBell";

const linkClass = ({ isActive }) =>
  `rounded px-2 py-1 ${isActive ? "bg-gray-900 text-white" : "hover:bg-gray-100"}`;

export default function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const isAuthor = user.role === "INSTRUCTOR" || user.role === "ADMIN";

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="min-h-screen bg-gray-50 text-gray-900">
      <header className="border-b bg-white">
        <nav className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-4 py-3">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Link to="/problems" className="mr-3 text-lg font-bold">
              PracticeForge
            </Link>
            <NavLink to="/dashboard" className={linkClass}>
              Dashboard
            </NavLink>
            <NavLink to="/problems" end className={linkClass}>
              Problems
            </NavLink>
            <NavLink to="/submissions" className={linkClass}>
              My submissions
            </NavLink>
            {/* Cosmetic: the API enforces who may see what. */}
            {isAuthor && (
              <NavLink to="/author" className={linkClass}>
                Author
              </NavLink>
            )}
            {isAuthor && (
              <NavLink to="/review" className={linkClass}>
                Review
              </NavLink>
            )}
            {user.role === "ADMIN" && (
              <NavLink to="/admin/sandbox" className={linkClass}>
                System
              </NavLink>
            )}
            {user.role === "ADMIN" && (
              <NavLink to="/admin/audit" className={linkClass}>
                Audit
              </NavLink>
            )}
          </div>
          <div className="flex items-center gap-3 text-sm">
            <NotificationBell />
            <span className="text-gray-600">
              {user.email} <span className="rounded bg-gray-100 px-2 py-0.5">{user.role}</span>
            </span>
            <button onClick={handleLogout} className="rounded border px-3 py-1 hover:bg-gray-100">
              Log out
            </button>
          </div>
        </nav>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}