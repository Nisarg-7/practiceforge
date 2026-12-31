import { Link, Navigate, Route, Routes } from "react-router-dom";

import ProtectedRoute from "./auth/ProtectedRoute";
import Layout from "./components/Layout";
import AdminAuditPage from "./pages/AdminAuditPage";
import AdminSandboxPage from "./pages/AdminSandboxPage";
import AuthorDashboardPage from "./pages/AuthorDashboardPage";
import CreateProblemPage from "./pages/CreateProblemPage";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";
import NotificationsPage from "./pages/NotificationsPage";
import ProblemDetailPage from "./pages/ProblemDetailPage";
import ProblemsPage from "./pages/ProblemsPage";
import RegisterPage from "./pages/RegisterPage";
import ReviewQueuePage from "./pages/ReviewQueuePage";
import SubmissionDetailPage from "./pages/SubmissionDetailPage";
import SubmissionsPage from "./pages/SubmissionsPage";

function NotFound() {
  return (
    <div className="p-8 text-center">
      <h1 className="text-2xl font-bold">Page not found</h1>
      <Link to="/problems" className="text-blue-600 underline">
        Back to problems
      </Link>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      <Route element={<ProtectedRoute />}>
        <Route element={<Layout />}>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/problems" element={<ProblemsPage />} />
          <Route path="/problems/:id" element={<ProblemDetailPage />} />
          <Route path="/submissions" element={<SubmissionsPage />} />
          <Route path="/submissions/:id" element={<SubmissionDetailPage />} />
          <Route path="/notifications" element={<NotificationsPage />} />
        </Route>
      </Route>

      {/* Role-restricted routes (cosmetic: the API enforces the real rules). */}
      <Route element={<ProtectedRoute roles={["INSTRUCTOR", "ADMIN"]} />}>
        <Route element={<Layout />}>
          <Route path="/problems/new" element={<CreateProblemPage />} />
          <Route path="/author" element={<AuthorDashboardPage />} />
          <Route path="/review" element={<ReviewQueuePage />} />
        </Route>
      </Route>

      <Route element={<ProtectedRoute roles={["ADMIN"]} />}>
        <Route element={<Layout />}>
          <Route path="/admin/sandbox" element={<AdminSandboxPage />} />
          <Route path="/admin/audit" element={<AdminAuditPage />} />
        </Route>
      </Route>

      <Route path="/" element={<Navigate to="/problems" replace />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}