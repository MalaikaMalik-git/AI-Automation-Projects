const TONE_BY_LABEL = {
  "Strong Fit": { fg: "var(--color-fit)", bg: "var(--color-fit-bg)" },
  "Manual Review": { fg: "var(--color-review)", bg: "var(--color-review-bg)" },
  "Low Match": { fg: "var(--color-miss)", bg: "var(--color-miss-bg)" },
  Error: { fg: "var(--color-miss)", bg: "var(--color-miss-bg)" },
};

export default function StatusBadge({ label }) {
  const tone = TONE_BY_LABEL[label] ?? { fg: "var(--color-ink-soft)", bg: "var(--color-paper)" };
  return (
    <span
      className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium"
      style={{ color: tone.fg, backgroundColor: tone.bg }}
    >
      <span aria-hidden="true" className="h-1.5 w-1.5 flex-none rounded-full" style={{ backgroundColor: tone.fg }} />
      {label}
    </span>
  );
}
