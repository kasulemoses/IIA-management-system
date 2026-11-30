/** Format a decimal-string amount from the API, e.g. "1500000.00" → "UGX 1,500,000". */
export function formatMoney(amount: string | number | null | undefined, currency = "UGX"): string {
  if (amount === null || amount === undefined || amount === "") return "—";
  const value = typeof amount === "number" ? amount : Number(amount);
  if (!Number.isFinite(value)) return String(amount);
  const whole = Number.isInteger(value);
  return `${currency} ${value.toLocaleString("en-US", {
    minimumFractionDigits: whole ? 0 : 2,
    maximumFractionDigits: 2,
  })}`;
}

export const METHOD_LABELS: Record<string, string> = {
  mtn_mobile_money: "MTN Mobile Money",
  airtel_money: "Airtel Money",
  bank_transfer: "Bank transfer",
  cash: "Cash",
  cheque: "Cheque",
  card: "Card",
  other: "Other",
};

export const KIND_LABELS: Record<string, string> = {
  membership_joining: "Joining fee",
  membership_subscription: "Subscription",
  membership_reactivation: "Reactivation",
  event: "Event",
  training: "Training",
  letter: "Letter",
  donation: "Donation",
  sponsorship: "Sponsorship",
  advertising: "Advertising",
  other: "Other",
};
