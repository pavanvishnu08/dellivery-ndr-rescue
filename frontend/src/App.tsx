import React from "react";
import { useHealthCheck } from "./hooks/useHealthCheck";
import { AppShell } from "./layouts/AppShell";
import { DashboardPage } from "./pages/DashboardPage";

export const App: React.FC = () => {
  const health = useHealthCheck();

  return (
    <AppShell health={health}>
      <DashboardPage health={health} />
    </AppShell>
  );
};

export default App;
