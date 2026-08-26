import type { CitationItem } from "../types/api";

/** Renders answer text, turning [n] markers into clickable buttons that
 * jump to the matching source card. The citation numbers/metadata come
 * entirely from the backend's `citations` array (application-owned, see
 * backend/app/generation/context.py) — this component never invents or
 * re-derives citation metadata, it only makes the existing [n] markers
 * in the answer text interactive. */
export function AnswerText({
  text,
  citations,
  onCitationClick,
}: {
  text: string;
  citations: CitationItem[];
  onCitationClick: (citationId: string) => void;
}) {
  const knownIds = new Set(citations.map((c) => c.citation_id));
  const parts = text.split(/(\[\d+\])/g);

  return (
    <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800">
      {parts.map((part, i) => {
        const match = part.match(/^\[(\d+)\]$/);
        if (match && knownIds.has(match[1])) {
          return (
            <button
              key={i}
              onClick={() => onCitationClick(match[1])}
              className="focus-ring mx-0.5 rounded bg-indigo-100 px-1 font-medium text-indigo-700 hover:bg-indigo-200"
            >
              [{match[1]}]
            </button>
          );
        }
        return <span key={i}>{part}</span>;
      })}
    </p>
  );
}
