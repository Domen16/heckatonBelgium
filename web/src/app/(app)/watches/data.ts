import "server-only";
import { api, unwrap } from "@/lib/api/server";
import type { ChangeRule, SourceRow, WatchTemplate } from "@/lib/api/models";

/** What the watch form needs: templates, rules and the approved publishers. */
export async function watchFormData() {
  const [templates, rules, sources] = await Promise.all([
    unwrap<WatchTemplate[]>(api().GET("/watch-templates")),
    unwrap<ChangeRule[]>(api().GET("/change-rules")),
    unwrap<SourceRow[]>(api().GET("/sources")),
  ]);
  const publishers = [...new Set(sources.filter((s) => s.status === "approved").map((s) => s.publisher))].sort();
  return { templates, rules, publishers };
}
