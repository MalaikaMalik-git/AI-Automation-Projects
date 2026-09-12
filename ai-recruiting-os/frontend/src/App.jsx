import { useState } from "react";
import CvDropzone from "./CvDropzone.jsx";
import ResultsPanel from "./ResultsPanel.jsx";
import { screenBatch, ScreeningRequestError } from "./api.js";

const MIN_JD_LENGTH = 40;

function FieldRow({ index, label, hint, error, htmlFor, children }) {
  return (
    <div className="flex gap-3.5 p-5">
      <div
        aria-hidden="true"
        className="flex h-6 w-6 flex-none items-center justify-center rounded bg-[var(--color-ledger-soft)] font-mono text-[11px] font-semibold text-[var(--color-ledger)]"
      >
        {index}
      </div>
      <div className="min-w-0 flex-1">
        <label htmlFor={htmlFor} className="mb-1.5 block text-sm font-medium text-[var(--color-ink)]">
          {label}
        </label>
        {children}
        {error ? (
          <p className="mt-1.5 text-xs text-[var(--color-miss)]">{error}</p>
        ) : hint ? (
          <p className="mt-1.5 text-xs text-[var(--color-ink-soft)]">{hint}</p>
        ) : null}
      </div>
    </div>
  );
}

export default function App() {
  const [jobTitle, setJobTitle] = useState("");
  const [jdText, setJdText] = useState("");
  const [cvFiles, setCvFiles] = useState([]);
  const [fieldErrors, setFieldErrors] = useState({});
  const [status, setStatus] = useState("idle"); // idle | submitting | done | error
  const [result, setResult] = useState(null);
  const [requestError, setRequestError] = useState(null);

  const isSubmitting = status === "submitting";

  function validate() {
    const errors = {};
    if (jdText.trim().length < MIN_JD_LENGTH) {
      errors.jdText = "Paste the full job description — this looks too short to screen against.";
    }
    if (cvFiles.length === 0) {
      errors.cvFiles = "Add at least one candidate CV (PDF) to screen.";
    }
    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (!validate()) return;

    setStatus("submitting");
    setRequestError(null);
    setResult(null);

    try {
      const batchResult = await screenBatch(jdText, cvFiles);
      setResult(batchResult);
      setStatus("done");
    } catch (err) {
      const message =
        err instanceof ScreeningRequestError
          ? err.message
          : "Something went wrong while screening this batch. Try again.";
      setRequestError(message);
      setStatus("error");
    }
  }

  function handleFilesChange(nextFiles) {
    setCvFiles(nextFiles);
    if (nextFiles.length > 0 && fieldErrors.cvFiles) {
      setFieldErrors((prev) => ({ ...prev, cvFiles: undefined }));
    }
  }

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[var(--color-paper)]">
      <header className="flex-none border-b border-[var(--color-line)]">
        <div className="mx-auto max-w-[1280px] px-6 py-5">
          <h1 className="text-xl font-semibold tracking-tight text-[var(--color-ink)]">
            AI Recruiting OS
          </h1>
          <p className="mt-0.5 text-sm text-[var(--color-ink-soft)]">
            Screen a batch of CVs against one job description.
          </p>
        </div>
      </header>

      <div className="mx-auto grid min-h-0 w-full max-w-[1280px] flex-1 grid-cols-1 gap-6 overflow-hidden p-6 lg:grid-cols-[minmax(360px,440px)_minmax(0,1fr)]">
        <div className="scroll-rail overflow-y-auto lg:pr-1">
          <form onSubmit={handleSubmit} noValidate>
            <div className="overflow-hidden rounded-lg border border-[var(--color-line)] bg-[var(--color-paper-raised)]">
              <div className="divide-y divide-[var(--color-line)]">
                <FieldRow
                  index="01"
                  label="Job title"
                  htmlFor="job-title"
                  hint="Labels this run for you. The system reads the actual role from the job description below."
                >
                  <input
                    id="job-title"
                    type="text"
                    value={jobTitle}
                    disabled={isSubmitting}
                    onChange={(e) => setJobTitle(e.target.value)}
                    placeholder="e.g. Associate AI Engineer"
                    className="w-full rounded-md border border-[var(--color-line)] bg-[var(--color-paper-sunken)] px-3 py-2 text-sm text-[var(--color-ink)] outline-none placeholder:text-[var(--color-ink-soft)] focus:border-[var(--color-ledger)] focus:ring-1 focus:ring-[var(--color-ledger)] disabled:opacity-60"
                  />
                </FieldRow>

                <FieldRow index="02" label="Job description" htmlFor="jd-text" error={fieldErrors.jdText}>
                  <textarea
                    id="jd-text"
                    rows={9}
                    value={jdText}
                    disabled={isSubmitting}
                    onChange={(e) => {
                      setJdText(e.target.value);
                      if (fieldErrors.jdText) setFieldErrors((prev) => ({ ...prev, jdText: undefined }));
                    }}
                    placeholder="Paste the full job description, including required and preferred qualifications."
                    aria-invalid={Boolean(fieldErrors.jdText)}
                    aria-describedby={fieldErrors.jdText ? "jd-text-error" : undefined}
                    className="w-full resize-y rounded-md border border-[var(--color-line)] bg-[var(--color-paper-sunken)] px-3 py-2 text-sm leading-relaxed text-[var(--color-ink)] outline-none placeholder:text-[var(--color-ink-soft)] focus:border-[var(--color-ledger)] focus:ring-1 focus:ring-[var(--color-ledger)] disabled:opacity-60"
                  />
                </FieldRow>

                <FieldRow index="03" label="Candidate CVs" error={fieldErrors.cvFiles}>
                  <CvDropzone files={cvFiles} onFilesChange={handleFilesChange} disabled={isSubmitting} />
                </FieldRow>
              </div>

              <div className="bg-[var(--color-paper-sunken)] px-5 py-4">
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="w-full rounded-md bg-[var(--color-ledger)] px-4 py-2.5 text-sm font-medium text-[var(--color-paper-sunken)] transition-colors hover:bg-[var(--color-ledger-hover)] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {isSubmitting
                    ? "Screening…"
                    : `Start screening${cvFiles.length ? ` · ${cvFiles.length} CV${cvFiles.length === 1 ? "" : "s"}` : ""}`}
                </button>
              </div>
            </div>
          </form>
        </div>

        <ResultsPanel
          status={status}
          jobTitle={jobTitle}
          cvCount={cvFiles.length}
          result={result}
          requestError={requestError}
        />
      </div>
    </div>
  );
}
