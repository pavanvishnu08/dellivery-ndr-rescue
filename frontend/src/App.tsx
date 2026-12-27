import React, { useState } from "react";
import { OpsSignInGate } from "./components/OpsSignInGate";
import { useHealthCheck } from "./hooks/useHealthCheck";
import { AppShell } from "./layouts/AppShell";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { ConversationsPage } from "./pages/ConversationsPage";
import { CustomerChatPage } from "./pages/CustomerChatPage";
import { OverviewPage } from "./pages/OverviewPage";
import { ShipmentDetailPage } from "./pages/ShipmentDetailPage";
import { ShipmentsPage } from "./pages/ShipmentsPage";
import { hasOpsCredentials } from "./services/api";
import type { ConsoleRoute } from "./types/ops";

const ROUTE_TITLES: Record<ConsoleRoute, string> = {
  overview: "Operations Overview",
  shipments: "NDR Shipments",
  conversations: "Conversation Workspace",
  analytics: "Metrics & Definitions",
};

export const App: React.FC = () => {
  const isCustomerChat = window.location.pathname.startsWith("/chat");
  if (isCustomerChat) {
    return <CustomerChatPage />;
  }

  return <OpsConsoleApp />;
};

const OpsConsoleApp: React.FC = () => {
  const health = useHealthCheck();
  const [route, setRoute] = useState<ConsoleRoute>("overview");
  const [selectedAwb, setSelectedAwb] = useState<string | null>(null);
  const [authenticated, setAuthenticated] = useState<boolean>(() => hasOpsCredentials());

  const handleSelectRoute = (next: ConsoleRoute) => {
    setSelectedAwb(null);
    setRoute(next);
  };

  return (
    <AppShell
      title={selectedAwb ? `Shipment ${selectedAwb}` : ROUTE_TITLES[route]}
      activeRoute={route}
      onSelectRoute={handleSelectRoute}
      health={health}
    >
      {!authenticated ? (
        <OpsSignInGate onAuthenticated={() => setAuthenticated(true)} />
      ) : selectedAwb ? (
        <ShipmentDetailPage awb={selectedAwb} onBack={() => setSelectedAwb(null)} />
      ) : route === "overview" ? (
        <OverviewPage onNavigate={handleSelectRoute} />
      ) : route === "shipments" ? (
        <ShipmentsPage onSelectAwb={(awb) => setSelectedAwb(awb)} />
      ) : route === "conversations" ? (
        <ConversationsPage />
      ) : (
        <AnalyticsPage />
      )}
    </AppShell>
  );
};

export default App;
