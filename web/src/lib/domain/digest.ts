import type { Citation, Digest, Sentence } from "@/lib/api/models";
import { stripCitations } from "./evidence";

export interface DigestSection {
  title: string;
  sentences: Sentence[];
}

const norm = (s: string) =>
  stripCitations(s)
    .replace(/\[[^\]]*\]\([^)]*\)/g, "") // markdown links (rendered citation labels)
    .replace(/[✓◐⚠✗]\s*\w[\w ,]*$/u, "") // trailing marks like "✓ verified"
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim()
    .toLowerCase();

/** Title and subtitle from the digest's own Markdown header. */
export function digestHeading(d: Digest): { title: string; subtitle: string | null } {
  const lines = d.markdown.split("\n");
  const h1 = lines.find((l) => l.startsWith("# "));
  const sub = lines.find((l) => /^_.*_$/.test(l.trim()));
  return {
    title: h1 ? h1.replace(/^#\s*(Briefing:\s*)?/, "") : `Digest #${d.id}`,
    subtitle: sub ? sub.trim().replace(/^_|_$/g, "") : null,
  };
}

/**
 * Puts the structured sentences under the Markdown's own section headings
 * ("Headlines", "Why this matters for you", "Watch next"), matched by their text.
 */
export function digestSections(d: Digest): DigestSection[] {
  const sentences = d.sentences ?? [];
  const bullets: { heading: string; text: string }[] = [];
  let heading = "";
  for (const line of d.markdown.split("\n")) {
    if (line.startsWith("## ")) heading = line.slice(3).trim();
    else if (line.startsWith("- ") && heading) bullets.push({ heading, text: norm(line.slice(2)) });
  }
  const order: string[] = [];
  const by = new Map<string, Sentence[]>();
  for (const s of sentences) {
    const key = norm(s.text).slice(0, 60);
    const hit = key ? bullets.find((b) => b.text.includes(key)) : undefined;
    const title = hit?.heading ?? (s.section === "headline" ? "Headlines" : "Analysis");
    if (!by.has(title)) {
      by.set(title, []);
      order.push(title);
    }
    by.get(title)!.push(s);
  }
  return order.map((title) => ({ title, sentences: by.get(title)! }));
}

/** Every distinct citation used by the kept sentences. */
export function digestCitations(d: Digest): Citation[] {
  const seen = new Map<string, Citation>();
  for (const s of d.sentences ?? []) for (const c of s.citations) seen.set(`${c.type}:${c.id}`, c);
  return [...seen.values()];
}

/** "Daily", "Weekly" or "All time" from a digest's period length. */
export function periodKind(from: string, to: string): string {
  const days = (new Date(to).getTime() - new Date(from).getTime()) / 86_400_000;
  if (days <= 1.5) return "Daily";
  if (days <= 8) return "Weekly";
  return "All time";
}
