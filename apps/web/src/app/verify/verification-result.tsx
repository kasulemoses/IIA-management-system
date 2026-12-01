import { Alert } from "@/components/ui/alert";
import type { Verification } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";

export function VerificationResult({ v }: { v: Verification }) {
  return (
    <Alert tone={v.good_standing ? "success" : "warning"} title={v.good_standing ? "Member in good standing" : v.status_label}>
      <p className="text-base font-semibold">{v.name}</p>
      {v.membership_number && <p>Membership number {v.membership_number}</p>}
      <p className="mt-1 text-xs">Checked {formatDateTime(v.checked_at)} (Kampala time).</p>
    </Alert>
  );
}
