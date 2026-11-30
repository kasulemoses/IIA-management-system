import { ApiError } from "./api/errors";

/** A message suitable for showing to the user. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const problems = (error.details as { problems?: string[] } | null)?.problems;
    if (problems?.length) return `${error.message} ${problems.join(" ")}`;
    return error.message;
  }
  return "Something went wrong. Please check your connection and try again.";
}
