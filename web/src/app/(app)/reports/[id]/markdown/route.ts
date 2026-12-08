import { getApiToken } from "@/lib/api/server";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

/** Download one edition as Markdown. Proxied so the API token stays on the server. */
export async function GET(_req: Request, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  if (!/^\d+$/.test(id)) return new Response("Not found", { status: 404 });
  const token = await getApiToken();
  if (!token) return new Response("Not logged in", { status: 401 });
  const r = await fetch(`${API_URL}/reports/${id}/markdown`, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
  if (!r.ok) return new Response(r.status === 404 ? "No such report" : "Could not load the report", { status: r.status });
  return new Response(await r.text(), {
    headers: {
      "Content-Type": "text/markdown; charset=utf-8",
      "Content-Disposition": `attachment; filename="market-radar-report-${id}.md"`,
    },
  });
}
