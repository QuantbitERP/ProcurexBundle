import { createLazyFileRoute } from "@tanstack/react-router";
import { useEffect } from "react";
import { AppShell } from "@/components/procurex/AppShell";

export const Route = createLazyFileRoute("/finance/budget-pro")({
  // AppShell renders its children only for users allowed here, so others are never redirected out
  component: () => (
    <AppShell title="Budget Pro" breadcrumb="Finance / Budget Pro">
      <BudgetRedirect />
    </AppShell>
  ),
});

function BudgetRedirect() {
  useEffect(() => {
    window.location.replace("https://construction-management.quantcloud.in/budget_dashboard");
  }, []);

  return <p className="p-6 text-sm font-medium text-muted-foreground animate-pulse">Redirecting to Budget Dashboard...</p>;
}
