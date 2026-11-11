import { useState } from "react";
import { createBrowserRouter, Route, RouterProvider, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { AskPage } from "./features/ask/AskPage";
import { CapturePage } from "./features/capture/CapturePage";
import { CustomerDetail } from "./features/customers/CustomerDetail";
import { CustomersPage } from "./features/customers/CustomersPage";
import { NotFoundPage } from "./features/NotFoundPage";
import { PrivacyPage } from "./features/privacy/PrivacyPage";
import { ReminderPage } from "./features/reminders/ReminderPage";
import { RemindersPage } from "./features/reminders/RemindersPage";
import { ReportsPage } from "./features/reports/ReportsPage";
import { ReviewPage } from "./features/review/ReviewPage";
import { ROUTE_PATTERNS } from "./routes";
import { DemoProvider } from "./state/DemoProvider";
import { LanguageProvider } from "./state/LanguageProvider";
import { NoticeProvider } from "./state/NoticeProvider";
import { OnlineProvider } from "./state/OnlineProvider";

/** The nine routes of Requirement 17.1 plus the not-found fallback (17.2). */
export function AppRoutes() {
  return (
    <Routes>
      <Route path={ROUTE_PATTERNS.capture} element={<CapturePage />} />
      <Route path={ROUTE_PATTERNS.review} element={<ReviewPage />} />
      <Route path={ROUTE_PATTERNS.customers} element={<CustomersPage />} />
      <Route path={ROUTE_PATTERNS.customer} element={<CustomerDetail />} />
      <Route path={ROUTE_PATTERNS.reminders} element={<RemindersPage />} />
      <Route path={ROUTE_PATTERNS.reminder} element={<ReminderPage />} />
      <Route path={ROUTE_PATTERNS.ask} element={<AskPage />} />
      <Route path={ROUTE_PATTERNS.reports} element={<ReportsPage />} />
      <Route path={ROUTE_PATTERNS.privacy} element={<PrivacyPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}

/**
 * A data router (not `<BrowserRouter>`) so that `useBlocker` works for the
 * unsaved-edit guard (Requirement 17.9). One splat route hosts the shell and
 * the descendant `<AppRoutes>`, so the route table stays in one place.
 */
function RoutedApp() {
  const [router] = useState(() =>
    createBrowserRouter([
      {
        path: "*",
        element: (
          <AppShell>
            <AppRoutes />
          </AppShell>
        ),
      },
    ]),
  );
  return <RouterProvider router={router} />;
}
export function App() {
  return (
    <ErrorBoundary>
      <LanguageProvider>
        <DemoProvider>
          <OnlineProvider>
            <NoticeProvider>
              <RoutedApp />
            </NoticeProvider>
          </OnlineProvider>
        </DemoProvider>
      </LanguageProvider>
    </ErrorBoundary>
  );
}
