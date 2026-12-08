import sys
import tempfile
from pathlib import Path

from app.agents.postmortem import build_postmortem, document_lines, pdf_bytes

ALARM = "payments-worker pods are crash-looping and the payment queue is not draining."
CITATION = "rb-payments-worker-crash # Fix"


def expect(ok: bool, label: str) -> bool:
    print(("PASS  " if ok else "FAIL  ") + label)
    return not ok


def written(lines: list[str]) -> bytes:
    data = pdf_bytes(lines)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "postmortem.pdf"
        path.write_bytes(data)
        return path.read_bytes()


def main() -> int:
    failed = False
    manual = build_postmortem(
        ALARM,
        "payments-worker",
        ["payments-worker"],
        False,
        "",
        "Needs Manual Investigation",
        "",
    )
    manual_pdf = written(document_lines(ALARM, "Needs Manual Investigation", "", manual, ""))
    failed = expect(
        manual.root_cause == "No reliable runbook."
        and manual.actions == ()
        and manual_pdf.startswith(b"%PDF")
        and b"Timeline" in manual_pdf
        and b"Root cause" in manual_pdf
        and b"Actions" in manual_pdf
        and b"No reliable runbook." in manual_pdf
        and b"restart" not in manual_pdf,
        "no runbook writes a record and does not invent an action",
    ) or failed

    try:
        matched = build_postmortem(
            ALARM,
            "payments-worker",
            ["payments-worker", "checkout-api"],
            True,
            CITATION,
            "Executed",
            "restart",
        )
    except Exception as exc:
        failed = expect(False, f"matched runbook writes timeline, root cause, and actions: {exc}") or failed
    else:
        matched_pdf = written(document_lines(ALARM, "Executed", "restart", matched, CITATION))
        text = matched_pdf.decode("latin-1", errors="replace")
        ok = (
            matched_pdf.startswith(b"%PDF")
            and "Timeline" in text
            and "Root cause" in text
            and "Actions" in text
            and CITATION in matched.root_cause
            and CITATION in text
            and any("restart" in line.lower() for line in matched.actions)
            and "payments-worker" in text
        )
        failed = expect(ok, "matched runbook writes timeline, root cause, and actions") or failed
        if not ok:
            print(f"        {matched.root_cause}")
            print(f"        {matched.actions}")

    if failed:
        print("FAIL")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())