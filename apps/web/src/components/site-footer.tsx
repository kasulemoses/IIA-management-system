import Link from "next/link";

import { BrandMark } from "@/components/brand";

const COLUMNS = [
  {
    title: "Membership",
    links: [
      { href: "/apply", label: "Apply to join" },
      { href: "/activate", label: "Activate your account" },
      { href: "/portal", label: "Member portal" },
    ],
  },
  {
    title: "Events",
    links: [
      { href: "/events", label: "Upcoming events" },
      { href: "/verify", label: "Check a membership" },
    ],
  },
  {
    title: "Institute",
    links: [{ href: "/staff", label: "Staff sign in" }],
  },
];

export function SiteFooter() {
  return (
    <footer className="mt-16 bg-navy-950 text-navy-100 dark:border-t dark:border-white/10">
      <div className="mx-auto grid max-w-6xl gap-10 px-4 py-12 sm:px-6 md:grid-cols-4">
        <div className="space-y-3">
          <BrandMark tone="light" />
          <p className="text-sm text-navy-200">
            Advancing the internal audit profession in Uganda: membership, events and continuing professional
            development.
          </p>
        </div>
        {COLUMNS.map((c) => (
          <div key={c.title}>
            <p className="text-sm font-semibold text-white">{c.title}</p>
            <ul className="mt-3 space-y-2 text-sm">
              {c.links.map((l) => (
                <li key={l.href}>
                  <Link href={l.href} className="text-navy-200 transition-colors hover:text-white">
                    {l.label}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="border-t border-white/10">
        <p className="mx-auto max-w-6xl px-4 py-5 text-xs text-navy-300 sm:px-6">
          © Institute of Internal Auditors Uganda. An affiliate of The Institute of Internal Auditors.
        </p>
      </div>
    </footer>
  );
}
