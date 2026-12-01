import type { SupportMessage } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";

/** A support conversation, shared by the member portal and the staff inbox. */
export function Conversation({ messages, mine }: { messages: SupportMessage[]; mine: "member" | "staff" }) {
  return (
    <ol className="space-y-3">
      {messages.map((m) => {
        const own = (mine === "staff") === m.from_staff;
        return (
          <li key={m.id} className={cn("flex", own ? "justify-end" : "justify-start")}>
            <div
              className={cn(
                "max-w-[85%] rounded-card border px-4 py-3 text-sm",
                m.from_staff ? "border-brand-200 bg-brand-50" : "border-border bg-surface",
              )}
            >
              <p className="mb-1 text-xs text-fg-muted">
                <span className="font-medium text-fg">{m.from_staff ? `${m.author_name} · IIA Uganda` : m.author_name}</span>
                {" · "}
                {formatDateTime(m.created_at)}
              </p>
              <p className="whitespace-pre-line">{m.body}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
