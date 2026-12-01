import Link from "next/link";

export function SiteHeader() {
  return (
    <header className="border-b border-border bg-surface">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
        <Link href="/" className="flex items-center gap-3">
          <span
            aria-hidden
            className="grid size-9 place-items-center rounded-lg bg-brand-800 text-sm font-bold text-white"
          >
            IIA
          </span>
          <span className="leading-tight">
            <span className="block text-sm font-semibold text-fg">IIA Uganda</span>
            <span className="block text-xs text-fg-muted">Institute of Internal Auditors</span>
          </span>
        </Link>
        <nav className="flex items-center gap-5 text-sm font-medium">
          <Link href="/events" className="text-fg hover:text-brand-700">
            Events
          </Link>
          <Link href="/staff" className="text-brand-700 hover:underline">
            Staff portal
          </Link>
        </nav>
      </div>
    </header>
  );
}
