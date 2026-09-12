import StatusBadge from "./StatusBadge.jsx";

const TONE_BY_LABEL = {
  "Strong Fit": "var(--color-fit)",
  "Manual Review": "var(--color-review)",
  "Low Match": "var(--color-miss)",
  Error: "var(--color-miss)",
};

function recommendationFor(item) {
  if (item.status === "error") return "Error";
  return item.screening?.score_result?.recommendation ?? "Manual Review";
}

function scoreFor(item) {
  return item.screening?.score_result?.score;
}

function SummaryStat({ value, label }) {
  return (
    <div className="flex flex-col">
      <span className="font-mono text-lg font-semibold tabular-nums text-[var(--color-ink)]">{value}</span>
      <span className="text-xs text-[var(--color-ink-soft)]">{label}</span>
    </div>
  );
}

function ScoreMeter({ score, label }) {
  const color = TONE_BY_LABEL[label] ?? "var(--color-ink-soft)";
  return (
    <div className="flex items-center gap-2" title={`Score ${score.toFixed(0)} / 100`}>
      <span className="w-6 text-right font-mono text-xs tabular-nums text-[var(--color-ink-soft)]">
        {score.toFixed(0)}
      </span>
      <span className="h-1.5 w-10 overflow-hidden rounded-full bg-[var(--color-line)]" aria-hidden="true">
        <span
          className="block h-full rounded-full"
          style={{ width: `${Math.min(Math.max(score, 0), 100)}%`, backgroundColor: color }}
        />
      </span>
    </div>
  );
}

function SyncNote({ result }) {
  const airtableOk = !result.airtable_error && result.airtable_results.length > 0;
  const airtableNote = result.airtable_error
    ? `Airtable sync failed: ${result.airtable_error}`
    : airtableOk
    ? `Logged to Airtable (${result.airtable_results.length} row${result.airtable_results.length === 1 ? "" : "s"}).`
    : null;

  const slackNote =
    result.slack.status === "sent" || result.slack.status === "partial"
      ? "Summary posted to Slack."
      : result.slack.status === "skipped"
      ? null // not configured for this run — not worth alarming a recruiter about
      : `Slack notification failed: ${result.slack.error ?? "unknown error"}`;

  const notes = [airtableNote, slackNote].filter(Boolean);
  if (notes.length === 0) return null;

  return (
    <ul className="mt-4 space-y-1 border-t border-[var(--color-line)] pt-3 text-xs text-[var(--color-ink-soft)]">
      {notes.map((note) => (
        <li key={note}>{note}</li>
      ))}
    </ul>
  );
}

function PanelShell({ title, subtitle, children }) {
  return (
    <div className="flex min-h-0 flex-col overflow-hidden rounded-lg border border-[var(--color-line)] bg-[var(--color-paper-raised)]">
      <div className="flex-none border-b border-[var(--color-line)] px-6 py-4">
        <h2 className="text-base font-semibold text-[var(--color-ink)]">{title}</h2>
        {subtitle && <p className="mt-0.5 text-xs text-[var(--color-ink-soft)]">{subtitle}</p>}
      </div>
      <div className="scroll-rail min-h-0 flex-1 overflow-y-auto px-6 py-5">{children}</div>
    </div>
  );
}

function EmptyState() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 py-12 text-center">
      <svg
        aria-hidden="true"
        width="28"
        height="28"
        viewBox="0 0 24 24"
        fill="none"
        stroke="var(--color-ink-soft)"
        strokeWidth="1.4"
      >
        <rect x="4" y="3" width="16" height="18" rx="1.5" />
        <path d="M8 8h8M8 12h8M8 16h5" />
      </svg>
      <p className="text-sm font-medium text-[var(--color-ink)]">No results yet</p>
      <p className="max-w-[26rem] text-xs text-[var(--color-ink-soft)]">
        Fill in the job description and add candidate CVs on the left, then start screening —
        results will fill in here as each CV is scored.
      </p>
    </div>
  );
}

function ProcessingState({ label, count }) {
  const rows = Math.min(Math.max(count, 1), 8);
  return (
    <div>
      <div className="animate-pulse divide-y divide-[var(--color-line)]" role="status">
        {Array.from({ length: rows }).map((_, i) => (
          <div key={i} className="flex items-center justify-between gap-4 py-3">
            <div className="min-w-0 flex-1 space-y-1.5">
              <div className="h-3 w-36 rounded bg-[var(--color-line)]" />
              <div className="h-2.5 w-52 rounded bg-[var(--color-line)] opacity-60" />
            </div>
            <div className="h-5 w-20 flex-none rounded-full bg-[var(--color-line)]" />
          </div>
        ))}
      </div>
      <p className="mt-4 text-xs text-[var(--color-ink-soft)]">
        Screening {count} CV{count === 1 ? "" : "s"} against {label || "the job description"} — running the
        full batch before returning, so larger batches can take a minute or two.
      </p>
    </div>
  );
}

function ErrorState({ message }) {
  return (
    <div role="alert" className="flex gap-3">
      <div
        aria-hidden="true"
        className="flex h-6 w-6 flex-none items-center justify-center rounded-full bg-[var(--color-miss-bg)] text-xs font-semibold text-[var(--color-miss)]"
      >
        !
      </div>
      <div>
        <p className="text-sm font-medium text-[var(--color-ink)]">The batch didn't complete</p>
        <p className="mt-1 text-sm text-[var(--color-ink-soft)]">{message}</p>
      </div>
    </div>
  );
}

function Done({ result }) {
  return (
    <div>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex gap-6">
          <SummaryStat value={result.total} label="CVs" />
          <SummaryStat value={result.completed_count} label="Parsed cleanly" />
          <SummaryStat value={result.manual_review_count} label="Flagged by pipeline" />
          <SummaryStat value={result.error_count} label="Errors" />
        </div>
      </div>
      <p className="mt-2 text-xs text-[var(--color-ink-soft)]">
        "Flagged by pipeline" means parsing or classification needed a fallback — separate from the
        score-based recommendation shown on each row below.
      </p>

      <ul className="mt-4 divide-y divide-[var(--color-line)]">
        {result.items.map((item) => {
          const score = scoreFor(item);
          const label = recommendationFor(item);
          const pipelineFlagged = item.status === "manual_review_required";
          return (
            <li key={item.source_file} className="flex items-center justify-between gap-4 py-3">
              <div className="min-w-0">
                <p className="flex items-center gap-2 truncate text-sm font-medium text-[var(--color-ink)]">
                  <span className="truncate">{item.screening?.candidate_name || item.source_file}</span>
                  {pipelineFlagged && (
                    <span
                      className="flex-none rounded border border-[var(--color-line)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--color-ink-soft)]"
                      title="Parsing or classification needed a fallback for this file."
                    >
                      pipeline flag
                    </span>
                  )}
                </p>
                <p className="truncate text-xs text-[var(--color-ink-soft)]">
                  {item.source_file}
                  {item.error ? ` — ${item.error}` : ""}
                </p>
              </div>
              <div className="flex flex-shrink-0 items-center gap-3">
                {typeof score === "number" && <ScoreMeter score={score} label={label} />}
                <StatusBadge label={label} />
              </div>
            </li>
          );
        })}
      </ul>

      <SyncNote result={result} />
    </div>
  );
}

/**
 * @param {{
 *   status: "idle" | "submitting" | "done" | "error",
 *   jobTitle: string,
 *   cvCount: number,
 *   result: import('./api').ScreenBatchResult | null,
 *   requestError: string | null,
 * }} props
 */
export default function ResultsPanel({ status, jobTitle, cvCount, result, requestError }) {
  if (status === "submitting") {
    return (
      <PanelShell title={`Screening ${jobTitle || "this batch"}…`} subtitle={`${cvCount} CV${cvCount === 1 ? "" : "s"} in progress`}>
        <ProcessingState label={jobTitle} count={cvCount} />
      </PanelShell>
    );
  }

  if (status === "done" && result) {
    return (
      <PanelShell title={`Results for ${result.role_title || "this batch"}`}>
        <div className="animate-[fade-in_0.25s_ease-out]">
          <Done result={result} />
        </div>
      </PanelShell>
    );
  }

  if (status === "error" && requestError) {
    return (
      <PanelShell title="Results">
        <ErrorState message={requestError} />
      </PanelShell>
    );
  }

  return (
    <PanelShell title="Results">
      <EmptyState />
    </PanelShell>
  );
}
