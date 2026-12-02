"use client";

import { Menu, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState } from "react";

import { BrandMark } from "@/components/brand";
import { ThemeToggle } from "@/components/theme-toggle";
import { buttonClasses } from "@/components/ui/button";
import { cn } from "@/lib/cn";

const LINKS = [
  { href: "/events", label: "Events" },
  { href: "/apply", label: "Become a member" },
  { href: "/verify", label: "Check a membership" },
];

/** The URL is only known at request time, so it streams in; until then no link is highlighted. */
export function SiteHeader() {
  return (
    <Suspense fallback={<Header pathname="" />}>
      <HeaderWithPath />
    </Suspense>
  );
}

function HeaderWithPath() {
  return <Header pathname={usePathname()} />;
}

function Header({ pathname }: { pathname: string }) {
  const [open, setOpen] = useState(false);

  return (
    <header className="sticky top-0 z-30 border-b border-border/80 bg-surface/90 backdrop-blur supports-[backdrop-filter]:bg-surface/75">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
        <BrandMark />
        <nav aria-label="Main" className="hidden items-center gap-1 md:flex">
          {LINKS.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              className={cn(
                "rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                pathname.startsWith(l.href) ? "text-brand-800" : "text-fg-muted hover:bg-brand-50 hover:text-fg",
              )}
            >
              {l.label}
            </Link>
          ))}
        </nav>
        <div className="hidden items-center gap-2 md:flex">
          <ThemeToggle className="mr-1" />
          <Link href="/staff" className="px-2 text-sm font-medium text-fg-muted hover:text-fg">
            Staff
          </Link>
          <Link href="/portal" className={buttonClasses("primary", "sm")}>
            Member sign in
          </Link>
        </div>
        <button
          type="button"
          className="grid size-10 place-items-center rounded-lg text-fg hover:bg-brand-50 md:hidden"
          aria-label={open ? "Close menu" : "Open menu"}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
      </div>
      {open && (
        <nav aria-label="Main" className="border-t border-border bg-surface px-4 pb-4 md:hidden">
          {LINKS.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              onClick={() => setOpen(false)}
              className="block rounded-lg px-3 py-3 text-sm font-medium text-fg hover:bg-brand-50"
            >
              {l.label}
            </Link>
          ))}
          <div className="flex items-center justify-between px-3 py-3">
            <span className="text-sm font-medium text-fg">Theme</span>
            <ThemeToggle />
          </div>
          <div className="mt-2 grid grid-cols-2 gap-2">
            <Link href="/portal" onClick={() => setOpen(false)} className={buttonClasses("primary")}>
              Member sign in
            </Link>
            <Link href="/staff" onClick={() => setOpen(false)} className={buttonClasses("secondary")}>
              Staff
            </Link>
          </div>
        </nav>
      )}
    </header>
  );
}
