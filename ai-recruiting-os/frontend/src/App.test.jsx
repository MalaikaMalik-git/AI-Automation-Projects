import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "./App.jsx";

const VALID_JD = "A".repeat(50); // clears the MIN_JD_LENGTH validation bar

function makeFile(name) {
  return new File(["%PDF-1.4 fake content"], name, { type: "application/pdf" });
}

function sampleScreenBatchResult(overrides = {}) {
  return {
    role_title: "Associate AI Engineer",
    total: 2,
    completed_count: 1,
    manual_review_count: 0,
    error_count: 1,
    items: [
      {
        source_file: "ayesha.pdf",
        status: "completed",
        error: null,
        screening: {
          candidate_name: "Ayesha Raza",
          role_title: "Associate AI Engineer",
          score_result: {
            score: 92,
            strong_count: 5,
            partial_count: 1,
            missing_count: 0,
            uncertain_count: 0,
            critical_unmet: false,
            has_uncertain: false,
            recommendation: "Strong Fit",
          },
          evidence: [],
          processing_status: "completed",
          retry_count: 0,
          used_manual_review_fallback: false,
          parse_warnings: [],
        },
      },
      {
        source_file: "broken.pdf",
        status: "error",
        error: "unreadable PDF",
        screening: null,
      },
    ],
    airtable_results: [
      { source_file: "ayesha.pdf", status: "uploaded", airtable_record_id: "rec001", error: null },
      { source_file: "broken.pdf", status: "uploaded", airtable_record_id: "rec002", error: null },
    ],
    airtable_base_url: "https://airtable.com/appFake",
    airtable_error: null,
    slack: { status: "sent", summary_sent: true, alerts_attempted: 0, alerts_sent: 0, error: null },
    ...overrides,
  };
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("App (Day 3 Session 4 — one-screen recruiter UI)", () => {
  it("renders the required single-screen elements: job title, JD textarea, CV picker, submit button", () => {
    render(<App />);
    expect(screen.getByLabelText(/job title/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/job description/i)).toBeInTheDocument();
    expect(screen.getByText(/drop cvs here/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /start screening/i })).toBeInTheDocument();
  });

  it("shows inline validation and does not call the API when the form is empty", async () => {
    const fetchSpy = vi.spyOn(global, "fetch");
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("button", { name: /start screening/i }));

    expect(await screen.findByText(/paste the full job description/i)).toBeInTheDocument();
    expect(await screen.findByText(/add at least one candidate cv/i)).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("submits jd_text and cv_files as multipart form data and renders the completion state", async () => {
    const fetchSpy = vi.spyOn(global, "fetch").mockResolvedValue({
      ok: true,
      json: async () => sampleScreenBatchResult(),
    });
    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByLabelText(/job description/i), VALID_JD);
    await user.upload(screen.getByTestId("cv-file-input"), [makeFile("ayesha.pdf"), makeFile("broken.pdf")]);
    await user.click(screen.getByRole("button", { name: /start screening/i }));

    // Request shape: multipart form data hitting /screen-batch with jd_text + cv_files.
    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(1));
    const [url, options] = fetchSpy.mock.calls[0];
    expect(url).toMatch(/\/screen-batch$/);
    expect(options.method).toBe("POST");
    expect(options.body).toBeInstanceOf(FormData);
    expect(options.body.get("jd_text")).toBe(VALID_JD);
    expect(options.body.getAll("cv_files")).toHaveLength(2);

    // Completion state: summary counts + per-candidate rows + sync note.
    expect(await screen.findByText(/results for associate ai engineer/i)).toBeInTheDocument();
    expect(screen.getByText("Ayesha Raza")).toBeInTheDocument();
    expect(screen.getByText("Strong Fit")).toBeInTheDocument();
    expect(screen.getByText(/unreadable pdf/i)).toBeInTheDocument();
    expect(screen.getByText(/logged to airtable/i)).toBeInTheDocument();
    expect(screen.getByText(/posted to slack/i)).toBeInTheDocument();
  });

  it("shows a request-level error banner (not a crash) when the API call fails", async () => {
    vi.spyOn(global, "fetch").mockRejectedValue(new TypeError("network error"));
    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByLabelText(/job description/i), VALID_JD);
    await user.upload(screen.getByTestId("cv-file-input"), [makeFile("ayesha.pdf")]);
    await user.click(screen.getByRole("button", { name: /start screening/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't reach the screening service/i);
  });

  it("surfaces the backend's error detail on a non-2xx response", async () => {
    vi.spyOn(global, "fetch").mockResolvedValue({
      ok: false,
      status: 422,
      statusText: "Unprocessable Entity",
      json: async () => ({ detail: "Could not parse job description: empty text" }),
    });
    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByLabelText(/job description/i), VALID_JD);
    await user.upload(screen.getByTestId("cv-file-input"), [makeFile("ayesha.pdf")]);
    await user.click(screen.getByRole("button", { name: /start screening/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/could not parse job description/i);
  });
});
