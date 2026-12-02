import type { ReactNode } from "react";

import { Card } from "@/components/ui/card";

export function AuthCard({
  title,
  description,
  children,
  footer,
}: {
  title: string;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <>
      <Card className="p-8 shadow-xl shadow-black/5">
        <span
          aria-hidden
          className="mb-5 grid size-10 place-items-center rounded-lg bg-primary text-[13px] font-bold text-white shadow-sm"
        >
          IIA
        </span>
        <h1 className="text-xl font-semibold tracking-tight text-brand-950">{title}</h1>
        {description && <p className="mt-1 text-sm text-fg-muted">{description}</p>}
        <div className="mt-6">{children}</div>
      </Card>
      {footer && <div className="mt-4 text-center text-sm text-fg-muted">{footer}</div>}
    </>
  );
}
