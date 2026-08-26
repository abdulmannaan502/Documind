import { useRef, useState, type DragEvent } from "react";
import { Button } from "./ui/Button";
import { Spinner } from "./ui/States";

// Mirrors backend/app/ingestion/validation.py's ALLOWED_CONTENT_TYPES keys
// and settings.MAX_UPLOAD_SIZE_MB's default — client-side only as a fast,
// friendly check. The backend re-validates everything regardless and is
// the actual authority; this just avoids a pointless upload attempt.
const ALLOWED_EXTENSIONS = ["pdf", "docx", "txt", "md"];
const MAX_SIZE_BYTES = 25 * 1024 * 1024;

export type UploadStage = "idle" | "uploading" | "indexing";

interface UploadDropzoneProps {
  onFileSelected: (file: File) => void;
  stage: UploadStage;
  progress: number;
}

function validate(file: File): string | null {
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  if (!ALLOWED_EXTENSIONS.includes(ext)) {
    return `Unsupported file type ".${ext}". Supported: ${ALLOWED_EXTENSIONS.join(", ")}.`;
  }
  if (file.size > MAX_SIZE_BYTES) {
    return "File is too large. Maximum size is 25 MB.";
  }
  if (file.size === 0) {
    return "File is empty.";
  }
  return null;
}

export function UploadDropzone({ onFileSelected, stage, progress }: UploadDropzoneProps) {
  const [isDragging, setIsDragging] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const isBusy = stage !== "idle";

  function handleFile(file: File) {
    const error = validate(file);
    if (error) {
      setValidationError(error);
      return;
    }
    setValidationError(null);
    onFileSelected(file);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsDragging(false);
    if (isBusy) return;
    const file = event.dataTransfer.files?.[0];
    if (file) handleFile(file);
  }

  return (
    <div>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!isBusy) setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        className={`flex flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed px-6 py-10 text-center transition-colors ${
          isDragging ? "border-indigo-400 bg-indigo-50" : "border-slate-300 bg-white"
        }`}
      >
        {isBusy ? (
          <>
            <Spinner className="h-6 w-6" />
            <p className="text-sm font-medium text-slate-700">
              {stage === "uploading" ? `Uploading${progress > 0 ? ` (${progress}%)` : "..."}` : "Indexing document..."}
            </p>
            <p className="text-xs text-slate-400">
              {stage === "uploading"
                ? "Reading and parsing your file."
                : "Generating embeddings and building the search index. This happens synchronously and may take a moment."}
            </p>
          </>
        ) : (
          <>
            <p className="text-sm font-medium text-slate-700">Drag and drop a document here</p>
            <p className="text-xs text-slate-400">PDF, DOCX, TXT, or MD — up to 25 MB</p>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => inputRef.current?.click()}
            >
              Choose file
            </Button>
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,.docx,.txt,.md"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) handleFile(file);
                e.target.value = "";
              }}
            />
          </>
        )}
      </div>
      {validationError && <p className="mt-2 text-sm text-red-600">{validationError}</p>}
    </div>
  );
}
