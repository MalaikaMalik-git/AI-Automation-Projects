// Calls the Day 3 /screen-batch endpoint (src/api.py). The backend parses
// the job title out of the JD text itself (src/jd_parser.py) — this screen
// never sends a separate title field, only jd_text and the CV files.

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export class ScreeningRequestError extends Error {
  constructor(message, { status } = {}) {
    super(message);
    this.name = "ScreeningRequestError";
    this.status = status;
  }
}

/**
 * Submit one JD + a batch of CV files for screening.
 * @param {string} jdText
 * @param {File[]} cvFiles
 * @returns {Promise<import('./types').ScreenBatchResult>}
 */
export async function screenBatch(jdText, cvFiles) {
  const formData = new FormData();
  formData.append("jd_text", jdText);
  for (const file of cvFiles) {
    formData.append("cv_files", file);
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}/screen-batch`, {
      method: "POST",
      body: formData,
    });
  } catch {
    throw new ScreeningRequestError(
      `Couldn't reach the screening service at ${API_BASE_URL}. Check that the API is running.`
    );
  }

  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {
      // response wasn't JSON — fall back to statusText
    }
    throw new ScreeningRequestError(detail, { status: response.status });
  }

  return response.json();
}
