import ReactMarkdown from "react-markdown";
import { ExternalLink } from "@/components/external-link";

/** Older digests were stored before per-sentence evidence existed: their Markdown, with safe links only. */
export function LegacyMarkdown({ markdown }: { markdown: string }) {
  return (
    <article className="prose-sm rounded-lg border bg-card p-5 shadow-xs [&_h1]:hidden [&_h2]:mt-4 [&_h2]:mb-2 [&_h2]:font-semibold [&_li]:ml-4 [&_li]:list-disc">
      <ReactMarkdown components={{ a: ({ href, children }) => <ExternalLink href={href}>{children}</ExternalLink> }}>{markdown}</ReactMarkdown>
    </article>
  );
}
