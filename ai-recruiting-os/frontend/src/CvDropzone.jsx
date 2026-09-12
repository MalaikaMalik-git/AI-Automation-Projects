import { useCallback, useRef, useState } from "react";

function isPdf(file) {
  return file.name.toLowerCase().endsWith(".pdf");
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * @param {{ files: File[], onFilesChange: (files: File[]) => void, disabled: boolean }} props
 */
export default function CvDropzone({ files, onFilesChange, disabled }) {
  const [isDraggingOver, setIsDraggingOver] = useState(false);
  const inputRef = useRef(null);

  const addFiles = useCallback(
    (incoming) => {
      const incomingArray = Array.from(incoming);
      const pdfs = incomingArray.filter(isPdf);
      const nonPdfCount = incomingArray.length - pdfs.length;

      // De-dupe by name+size so dropping the same folder twice doesn't
      // double up the batch.
      const existingKeys = new Set(files.map((f) => `${f.name}:${f.size}`));
      const newOnes = pdfs.filter((f) => !existingKeys.has(`${f.name}:${f.size}`));

      onFilesChange([...files, ...newOnes], { skippedNonPdf: nonPdfCount });
    },
    [files, onFilesChange]
  );

  const removeFile = (index) => {
    onFilesChange(files.filter((_, i) => i !== index));
  };

  return (
    <div>
      <div
        role="button"
        tabIndex={0}
        aria-disabled={disabled}
        onClick={() => !disabled && inputRef.current?.click()}
        onKeyDown={(e) => {
          if (!disabled && (e.key === "Enter" || e.key === " ")) inputRef.current?.click();
        }}
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled) setIsDraggingOver(true);
        }}
        onDragLeave={() => setIsDraggingOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setIsDraggingOver(false);
          if (!disabled) addFiles(e.dataTransfer.files);
        }}
        className={[
          "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-md border-2 border-dashed px-6 py-7 text-center transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-ledger)]",
          disabled ? "cursor-not-allowed opacity-60" : "",
          isDraggingOver
            ? "border-[var(--color-ledger)] bg-[var(--color-ledger-soft)]"
            : "border-[var(--color-line)] bg-[var(--color-paper-sunken)]",
        ].join(" ")}
      >
        <svg
          aria-hidden="true"
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke={isDraggingOver ? "var(--color-ledger)" : "var(--color-ink-soft)"}
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M12 16V4" />
          <path d="M7 9l5-5 5 5" />
          <path d="M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" />
        </svg>
        <p className="text-sm font-medium text-[var(--color-ink)]">
          Drop CVs here, or click to browse
        </p>
        <p className="text-xs text-[var(--color-ink-soft)]">PDF only · one file per candidate</p>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          disabled={disabled}
          data-testid="cv-file-input"
          className="hidden"
          onChange={(e) => {
            if (e.target.files?.length) addFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      {files.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {files.map((file, index) => (
            <li
              key={`${file.name}-${file.size}-${index}`}
              className="flex items-center gap-2.5 rounded-md border border-[var(--color-line)] bg-[var(--color-paper-sunken)] px-3 py-2 text-xs text-[var(--color-ink)]"
            >
              <svg
                aria-hidden="true"
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                stroke="var(--color-ink-soft)"
                strokeWidth="1.8"
                className="flex-none"
              >
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" strokeLinejoin="round" />
                <path d="M14 2v6h6" strokeLinejoin="round" />
              </svg>
              <span className="min-w-0 flex-1 truncate">{file.name}</span>
              <span className="flex-none font-mono text-[11px] text-[var(--color-ink-soft)]">
                {formatSize(file.size)}
              </span>
              {!disabled && (
                <button
                  type="button"
                  onClick={() => removeFile(index)}
                  aria-label={`Remove ${file.name}`}
                  className="flex-none text-[var(--color-ink-soft)] hover:text-[var(--color-miss)]"
                >
                  ×
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
