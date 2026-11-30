import { afterEach, describe, expect, it, vi } from "vitest";

import { apiFetch } from "./client";
import { ApiError } from "./errors";

function mockFetch(status: number, body: unknown) {
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(typeof body === "string" ? body : JSON.stringify(body), { status }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("apiFetch", () => {
  it("calls the API service with the version prefix and returns JSON", async () => {
    vi.stubEnv("API_URL", "http://api.test");
    const fetchMock = mockFetch(200, { status: "ok" });

    await expect(apiFetch("/health")).resolves.toEqual({ status: "ok" });
    expect(fetchMock.mock.calls[0][0]).toBe("http://api.test/api/v1/health");
  });

  it("serialises json bodies and sets the content type", async () => {
    const fetchMock = mockFetch(200, {});
    await apiFetch("/things", { method: "POST", json: { amount: 450000 } });

    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(init.body).toBe('{"amount":450000}');
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });

  it("throws ApiError carrying the uniform error envelope", async () => {
    mockFetch(404, {
      error: { code: "not_found", message: "Member not found", details: null, request_id: "r1" },
    });

    const error = await apiFetch("/members/x").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 404,
      code: "not_found",
      message: "Member not found",
      requestId: "r1",
    });
  });

  it("still throws ApiError for non-envelope error bodies", async () => {
    mockFetch(502, "Bad gateway");
    await expect(apiFetch("/health")).rejects.toMatchObject({ status: 502, code: "internal_error" });
  });
});
