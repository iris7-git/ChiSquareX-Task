import { useCallback, useMemo } from "react";
import { BatchPanel } from "./components/BatchPanel";
import { CsvUploadCard } from "./components/CsvUploadCard";
import { HealthBanner } from "./components/HealthBanner";
import { LeadDrawer } from "./components/LeadDrawer";
import { LeadTable } from "./components/LeadTable";
import { SettingsCard } from "./components/SettingsCard";
import { StatusTabs } from "./components/StatusTabs";
import { SubmitCard } from "./components/SubmitCard";
import { describeError } from "./lib/api";
import { dedupeById } from "./lib/format";
import { useLeadsList } from "./lib/hooks";
import { useUrlState } from "./lib/useUrlState";
import { ExportButton } from "./components/ExportButton";

export default function App() {
  const [url, setUrl] = useUrlState();
  const list = useLeadsList(url.status);

  const items = useMemo(() => dedupeById(list.data?.pages.flatMap((p) => p.items) ?? []), [list.data]);
  const counts = list.data?.pages[0]?.counts;

  const openLead = useCallback((id: string) => setUrl({ lead: id }), [setUrl]);
  const closeLead = useCallback(() => setUrl({ lead: null }), [setUrl]);
  const openBatch = useCallback((id: string) => setUrl({ batch: id }), [setUrl]);
  const closeBatch = useCallback(() => setUrl({ batch: null }), [setUrl]);

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-4 py-3">
          <h1 className="text-xl font-semibold">Lead Intake &amp; Triage</h1>
          <HealthBanner />
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 p-4">
        <SubmitCard onSubmitted={openLead} />
        <CsvUploadCard onUploaded={openBatch} />
        {url.batch && (
          <BatchPanel batchId={url.batch} selectedLeadId={url.lead} onOpenLead={openLead} onClose={closeBatch} />
        )}
        <SettingsCard />

        <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 pt-3">
            <StatusTabs value={url.status} counts={counts} onChange={(status) => setUrl({ status })} />
            <ExportButton key={url.status} status={url.status} />
          </div>
          <LeadTable
            items={items}
            selectedId={url.lead}
            onSelect={openLead}
            isLoading={list.isPending}
            errorMessage={list.isError ? describeError(list.error) : null}
            hasMore={list.hasNextPage}
            loadingMore={list.isFetchingNextPage}
            onLoadMore={() => void list.fetchNextPage()}
          />
        </section>
      </main>

      <LeadDrawer leadId={url.lead} onClose={closeLead} />
    </div>
  );
}