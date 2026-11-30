import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./components/Layout";
import { AppProvider } from "./context/AppContext";
import { AnomalyAlertsPage } from "./pages/AnomalyAlertsPage";
import { AuthPage } from "./pages/AuthPage";
import { DuplicateExplorerPage } from "./pages/DuplicateExplorerPage";
import { FeedbackReviewPage } from "./pages/FeedbackReviewPage";
import { HealthAnalyticsPage } from "./pages/HealthAnalyticsPage";
import { IssueIntelligencePage } from "./pages/IssueIntelligencePage";
import { LandingPage } from "./pages/LandingPage";
import { ModelMonitoringPage } from "./pages/ModelMonitoringPage";
import { RepositoriesPage } from "./pages/RepositoriesPage";
import { RepositoryOverviewPage } from "./pages/RepositoryOverviewPage";
import { ResolutionRiskPage } from "./pages/ResolutionRiskPage";
import { SettingsPage } from "./pages/SettingsPage";

export function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route element={<AppLayout />}>
            <Route path="/auth" element={<AuthPage />} />
            <Route path="/repositories" element={<RepositoriesPage />} />
            <Route path="/overview" element={<RepositoryOverviewPage />} />
            <Route path="/issues" element={<IssueIntelligencePage />} />
            <Route path="/duplicates" element={<DuplicateExplorerPage />} />
            <Route path="/risk" element={<ResolutionRiskPage />} />
            <Route path="/health" element={<HealthAnalyticsPage />} />
            <Route path="/anomalies" element={<AnomalyAlertsPage />} />
            <Route path="/monitoring" element={<ModelMonitoringPage />} />
            <Route path="/feedback" element={<FeedbackReviewPage />} />
            <Route path="/settings" element={<SettingsPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AppProvider>
  );
}

export default App;
