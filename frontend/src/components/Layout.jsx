import { Link, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/useAuth";

export default function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="min-h-screen bg-gray-50 text-gray-900">
      <header className="border-b bg-white">
        <nav className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
          <Link to="/problems" className="text-lg font-bold">
            PracticeForge
          </Link>
          <div className="flex items-center gap-4 text-sm">
            <span className="text-gray-600">
              {user.email} <span className="rounded bg-gray-100 px-2 py-0.5">{user.role}</span>
            </span>
            <button
              onClick={handleLogout}
              className="rounded border px-3 py-1 hover:bg-gray-100"
            >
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