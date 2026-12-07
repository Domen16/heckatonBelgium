/**
 * Evidence rules, independent of how they are drawn: which source chip a citation becomes, and which
 * verdict mark a sentence gets. Rendering lives in components/evidence.
 */
import type { Citation, GraphEdge, RemovedSentence, Sentence, SourceRef } from "@/lib/api/models";

/** What a source chip shows: publisher · date · link, plus the full label and dates on hover. */
export interface ChipData {
  kind: "claim" | "source" | "doc";
  publisher: string;
  date: string | null;
  url: string | null;
  label: string;
  dates: { label: string; value: string | null | undefined }[];
}

export type MarkKind = "supported" | "partly" | "not_supported" | "unverified" | "removed";

export interface MarkDetail {
  kind: MarkKind;
  reason?: string | null;
  checkedBy?: string | null;
  codeCheck?: string | null;
}

/** Citation markers like [claim:617] or [doc:120] are shown as chips, not as text. */
export function stripCitations(text: string): string {
  return text.replace(/\s*\[(?:claim|source|doc):\d+\]/gi, "").replace(/\s+([.,;:])/g, "$1").trim();
}

export function chipFromCitation(c: Citation): ChipData {
  return {
    kind: c.type,
    publisher: c.publisher,
    // documents: when published; data values: when it happened
    date: c.type === "doc" ? (c.published_at ?? null) : (c.happened_at ?? c.published_at ?? c.learned_at ?? null),
    url: c.url,
    label: c.label,
    dates: [
      { label: "Happened", value: c.happened_at },
      { label: "Published", value: c.published_at },
      { label: "Learned", value: c.learned_at },
    ],
  };
}

export function chipFromSource(s: SourceRef): ChipData {
  return {
    kind: s.title ? "doc" : "source",
    publisher: s.publisher,
    date: s.published_at ?? s.fetched_at,
    url: s.url,
    label: s.title ?? `${s.publisher} data`,
    dates: [
      { label: "Published", value: s.published_at },
      { label: "Fetched", value: s.fetched_at },
    ],
  };
}

export function chipFromEdge(e: GraphEdge): ChipData {
  return {
    kind: "doc",
    publisher: e.citation.publisher,
    date: e.published_at,
    url: e.citation.url,
    label: e.citation.label,
    dates: [
      { label: "Happened", value: e.happened_at },
      { label: "Published", value: e.published_at },
      { label: "Learned", value: e.learned_at },
    ],
  };
}

/** The mark for a kept sentence, or null when it needs none (e.g. an uncited "I don't know"). */
export function markForSentence(s: Sentence): MarkDetail | null {
  const codeCheck = s.code_check ? (s.code_check.ok ? "passed" : (s.code_check.reason ?? "failed")) : null;
  const v = s.verification;
  if (v) return { kind: v.verdict, reason: v.reason, checkedBy: v.model, codeCheck };
  if (s.citations.length > 0)
    return { kind: "unverified", reason: "The meaning check was off or failed for this sentence.", codeCheck };
  return null;
}

export function markForRemoved(r: RemovedSentence): MarkDetail {
  return {
    kind: "removed",
    reason: r.reason.replace(/^verifier:\s*/i, ""),
    checkedBy: r.removed_by === "verifier" ? "the verifier model" : "code (citation checker)",
  };
}

/** Graph lines are shown only when verified, so they are always ✓; this says by whom. */
export function markForEdge(e: GraphEdge): MarkDetail {
  const byCode = e.verdict === "by_code";
  return {
    kind: "supported",
    reason: byCode
      ? "Made by code from the document's own metadata (publisher, title, product names), not by a model."
      : (e.verdict_reason ?? "The verifier found this line in the quoted text."),
    checkedBy: byCode ? "code" : e.verifier_model,
    codeCheck: e.quote ? "the quote is in the source text" : null,
  };
}
