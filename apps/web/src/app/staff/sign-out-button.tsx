"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api/client";
import { goTo } from "@/lib/navigation";

export function SignOutButton({ className }: { className?: string }) {
  const [pending, setPending] = useState(false);
  return (
    <Button
      variant="secondary"
      size="sm"
      className={className}
      disabled={pending}
      onClick={async () => {
        setPending(true);
        await apiFetch("/auth/logout", { method: "POST" }).catch(() => undefined);
        goTo("/login");
      }}
    >
      Sign out
    </Button>
  );
}
