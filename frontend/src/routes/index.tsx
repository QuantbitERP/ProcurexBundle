import { createFileRoute } from "@tanstack/react-router";
import { Dashboard } from "@/components/procurex/Dashboard";

// AppShell, inside Dashboard, handles sign-in and access
export const Route = createFileRoute("/")({
  component: Dashboard,
});
