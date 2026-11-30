import Link from "next/link";

import { buttonClasses } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-lg px-6 py-24 text-center">
      <h1 className="text-2xl font-semibold text-fg">Page not found</h1>
      <p className="mt-2 text-fg-muted">The page you are looking for does not exist.</p>
      <Link href="/" className={`${buttonClasses("secondary")} mt-6`}>
        Back to home
      </Link>
    </div>
  );
}
