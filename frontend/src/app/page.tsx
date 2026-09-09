export default function HomePage() {
  return (
    <main className="min-h-screen p-8 max-w-5xl mx-auto flex flex-col gap-6">
      <header className="flex justify-between items-center pb-4 border-b border-[var(--border)]">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">MicroInsight</h1>
          <p className="text-sm text-neutral-500">
            Explainable, dependency-aware root cause analysis
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs px-2.5 py-1 rounded-full bg-amber-500/10 text-amber-600 dark:text-amber-400 font-medium border border-amber-500/20">
            Sample data
          </span>
          <span className="text-xs px-2.5 py-1 rounded-full bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 font-medium border border-emerald-500/20">
            System Online
          </span>
        </div>
      </header>

      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="p-4 rounded-xl border border-[var(--border)] bg-[var(--surface)]">
          <div className="text-xs text-neutral-500 uppercase font-medium">Services Tracked</div>
          <div className="text-3xl font-bold mt-1 tabular-nums">4</div>
          <div className="text-xs text-neutral-400 mt-1">Sample data baseline</div>
        </div>
        <div className="p-4 rounded-xl border border-[var(--border)] bg-[var(--surface)]">
          <div className="text-xs text-neutral-500 uppercase font-medium">Active Incidents</div>
          <div className="text-3xl font-bold mt-1 text-emerald-500 tabular-nums">0</div>
          <div className="text-xs text-neutral-400 mt-1">All systems operational</div>
        </div>
        <div className="p-4 rounded-xl border border-[var(--border)] bg-[var(--surface)]">
          <div className="text-xs text-neutral-500 uppercase font-medium">Ingest Status</div>
          <div className="text-3xl font-bold mt-1 tabular-nums">Ready</div>
          <div className="text-xs text-neutral-400 mt-1">OTLP HTTP Gateway listening</div>
        </div>
      </section>

      <section className="p-6 rounded-xl border border-[var(--border)] bg-[var(--surface)]">
        <h2 className="text-lg font-semibold mb-2">Getting Started</h2>
        <p className="text-sm text-neutral-500 mb-4">
          MicroInsight is scaffolded. Connect microservices via OTLP/HTTP to start ingesting telemetry.
        </p>
        <div className="p-3 bg-neutral-900 text-neutral-100 rounded-lg text-xs font-mono">
          POST http://localhost:8000/v1/traces (Header: x-microinsight-api-key: your-api-key)
        </div>
      </section>
    </main>
  );
}
