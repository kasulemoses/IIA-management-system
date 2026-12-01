import type { Metadata } from "next";

import { ApplicationWizard } from "./wizard";

export const metadata: Metadata = { title: "Your membership application" };

export default function ApplicationFormPage() {
  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <ApplicationWizard />
    </div>
  );
}
