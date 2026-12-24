import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { NavLink, Navigate, Route, Routes, useLocation } from "react-router";
import { AccountPage } from "../features/account/AccountPage";
import { LoginPage } from "../features/account/LoginPage";
import { SecondStepSetup } from "../features/account/SecondStepSetup";
import { SetPasswordPage } from "../features/account/SetPasswordPage";
import { AuditPage } from "../features/admin/AuditPage";
import { SettingsPage } from "../features/admin/SettingsPage";
import { UsersPage } from "../features/admin/UsersPage";
import { AnalysisPage } from "../features/analysis/AnalysisPage";
import { SavedPage } from "../features/analysis/SavedPage";
import { useExamine } from "../features/analysis/useExamine";
import { BatchPage } from "../features/batch/BatchPage";
import { CasePage } from "../features/cases/CasePage";
import { CasesPage } from "../features/cases/CasesPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { DisagreementsPage } from "../features/history/DisagreementsPage";
import { QualityPage } from "../features/detection/QualityPage";
import { RulesPage } from "../features/detection/RulesPage";
import { HistoryPage } from "../features/history/HistoryPage";
import { AllowlistPage } from "../features/indicators/AllowlistPage";
import { IndicatorsPage } from "../features/indicators/IndicatorsPage";
import { SheetPage } from "../components/form";
import type { Me } from "../lib/api";
import { Shell } from "./Shell";
import { ME, personKey, useMe, useSignOut } from "./session";

export function App() {
  const { pathname } = useLocation();
  const me = useMe();
  if (pathname === "/set-password") return <SetPasswordPage />;
  if (me.isPending) return <p role="status" className="p-8 text-muted">Loading…</p>;
  // What is on the screen stays when only a later check fails: it may hold typed text or codes.
  if (me.data === undefined) {
    return (
      <main className="p-8">
        <p role="alert" className="problem">
          {me.error?.message}
        </p>
        <button type="button" onClick={() => void me.refetch()} className="mt-4 min-h-11 text-lens">
          Try again
        </button>
      </main>
    );
  }
  if (!me.data) return <LoginPage />;
  // The key drops everything on the page, and the last email, when another person signs in.
  return <SignedIn key={personKey(me.data)} me={me.data} />;
}

function SignedIn({ me }: { me: Me }) {
  const examine = useExamine();
  const [settingUp, setSettingUp] = useState(false);
  // Once begun, it stays until the recovery codes are saved, even if "me" is loaded again.
  if (me.must_set_up_second_step && !settingUp) setSettingUp(true);
  if (settingUp) return <RequiredSetup me={me} onDone={() => setSettingUp(false)} />;
  const viewer = me.role === "viewer";
  const admin = me.role === "administrator";
  return (
    <Shell me={me}>
      <Routes>
        <Route path="/" element={viewer ? <Navigate to="/cases" replace /> : <AnalysisPage examine={examine} />} />
        <Route path="/account" element={<AccountPage me={me} />} />
        <Route path="/history" element={<HistoryPage viewer={viewer} />} />
        <Route path="/analyses/:id" element={<SavedPage examine={examine} viewer={viewer} />} />
        <Route path="/cases" element={<CasesPage viewer={viewer} />} />
        <Route path="/cases/:id" element={<CasePage me={me} />} />
        <Route path="/rules" element={<RulesPage />} />
        <Route path="/quality" element={<QualityPage />} />
        {!viewer && <Route path="/dashboard" element={<DashboardPage admin={admin} />} />}
        {!viewer && <Route path="/disagreements" element={<DisagreementsPage />} />}
        {!viewer && <Route path="/batches/:id" element={<BatchPage />} />}
        {!viewer && <Route path="/indicators" element={<IndicatorsPage />} />}
        {!viewer && <Route path="/allowlist" element={<AllowlistPage />} />}
        {admin && <Route path="/users" element={<UsersPage me={me} />} />}
        {admin && <Route path="/settings" element={<SettingsPage />} />}
        {admin && <Route path="/audit" element={<AuditPage />} />}
        <Route path="*" element={<Missing />} />
      </Routes>
    </Shell>
  );
}

/** The administrator requires the second step, and this person does not have it yet. */
function RequiredSetup({ me, onDone }: { me: Me; onDone: () => void }) {
  const client = useQueryClient();
  const leave = useSignOut();
  return (
    <SheetPage title="Add a second step.">
      <p className="mb-7 font-medium">
        Your administrator requires a code from your phone when you sign in. Set it up to continue.
      </p>
      <SecondStepSetup
        email={me.email}
        onDone={() => void client.invalidateQueries({ queryKey: ME }).then(onDone)}
      />
      <button
        type="button"
        disabled={leave.isPending}
        onClick={() => leave.mutate()}
        className="mt-6 min-h-11 text-sm underline underline-offset-4"
      >
        Sign out
      </button>
    </SheetPage>
  );
}

function Missing() {
  return (
    <main className="mx-auto max-w-[1400px] px-4 py-14 sm:px-8">
      <h1 className="page-title">This page does not exist.</h1>
      <NavLink to="/" className="mt-6 inline-block text-lens underline underline-offset-4">
        Go to the start page
      </NavLink>
    </main>
  );
}
