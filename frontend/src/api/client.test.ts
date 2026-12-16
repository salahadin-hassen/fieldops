import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, qs } from "./client";

afterEach(() => vi.unstubAllGlobals());

/** Run a request that must fail and return its typed error. */
async function failing(promise: Promise<unknown>): Promise<ApiError> {
  const error = await promise.then(
    () => undefined,
    (e: unknown) => e,
  );
  if (!(error instanceof ApiError)) throw new Error("expected an ApiError");
  return error;
}

describe("api client", () => {
  it("sends the CSRF token on unsafe requests only", async () => {
    document.cookie = "csrftoken=abc123";
    const fetchMock = vi.fn(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await api("POST", "orgs/acme/customers/", { name: "x" });
    await api("GET", "orgs/acme/customers/");
    const [post, get] = fetchMock.mock.calls as unknown as [[string, RequestInit], [string, RequestInit]];
    expect((post[1].headers as Record<string, string>)["X-CSRFToken"]).toBe("abc123");
    expect((get[1].headers as Record<string, string>)["X-CSRFToken"]).toBeUndefined();
    expect(post[1].credentials).toBe("same-origin");
  });

  it("raises the server's error envelope as an ApiError", async () => {
    vi.stubGlobal("fetch", async () =>
      new Response(JSON.stringify({ error: { code: "invalid_transition", message: "Cannot start", fields: {} } }), { status: 409 }),
    );
    const error = await failing(api("POST", "x/"));
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(409);
    expect(error.code).toBe("invalid_transition");
    expect(error.message).toBe("Cannot start");
  });

  it("turns a non-JSON server failure into a readable error", async () => {
    vi.stubGlobal("fetch", async () => new Response("<html>bad gateway</html>", { status: 502 }));
    const error = await failing(api("GET", "x/"));
    expect(error.code).toBe("server_error");
    expect(error.message).toContain("502");
  });

  it("reports network failures without crashing", async () => {
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("Failed to fetch");
    });
    const error = await failing(api("GET", "x/"));
    expect(error.code).toBe("network_error");
  });

  it("builds query strings without empty values", () => {
    expect(qs({ a: "1", b: "", c: undefined, d: 0, e: null })).toBe("?a=1&d=0");
    expect(qs({})).toBe("");
  });
});
