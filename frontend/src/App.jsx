import { Link, Navigate, Route, Routes } from "react-router-dom";

import ProtectedRoute from "./auth/ProtectedRoute";
import Layout from "./components/Layout";
import CreateProblemPage from "./pages/CreateProblemPage";
import LoginPage from "./pages/LoginPage";
import ProblemDetailPage from "./pages/ProblemDetailPage";
import ProblemsPage from "./pages/ProblemsPage";
import RegisterPage from "./pages/RegisterPage";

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
          <Route path="/problems" element={<ProblemsPage />} />
          <Route path="/problems/:id" element={<ProblemDetailPage />} />
        </Route>
      </Route>

      {/* Role-restricted route (cosmetic: the API enforces the real rule). */}
      <Route element={<ProtectedRoute roles={["INSTRUCTOR", "ADMIN"]} />}>
        <Route element={<Layout />}>
          <Route path="/problems/new" element={<CreateProblemPage />} />
        </Route>
      </Route>

      <Route path="/" element={<Navigate to="/problems" replace />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}