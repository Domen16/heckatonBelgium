/** Shown when an API call fails: the API's own message (403 texts come from the database rules). */
export function ErrorPanel({ title = "Something went wrong", message }: { title?: string; message: string }) {
  return (
    <div role="alert" className="rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm">
      <p className="font-semibold text-danger">{title}</p>
      <p className="mt-0.5 text-foreground/90">{message}</p>
    </div>
  );
}
