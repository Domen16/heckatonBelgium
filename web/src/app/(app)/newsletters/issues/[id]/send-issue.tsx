"use client";

import { useRouter } from "next/navigation";
import { Loader2, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useServerAction } from "@/hooks/use-server-action";
import { sendIssue } from "../../actions";

export function SendIssue({ issueId, newsletterId, sent }: { issueId: number; newsletterId: number; sent: boolean }) {
  const router = useRouter();
  const [pending, run] = useServerAction();
  return (
    <Button
      variant={sent ? "outline" : "default"}
      disabled={pending}
      onClick={() =>
        run(() => sendIssue(issueId, newsletterId), {
          success: (d) => (d.status === "sent" ? "Sent" : `Not sent: ${d.status}${d.detail ? ` (${d.detail})` : ""}`),
          onSuccess: () => router.refresh(),
        })
      }
    >
      {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Send aria-hidden />}
      {sent ? "Send again" : "Send this issue"}
    </Button>
  );
}
