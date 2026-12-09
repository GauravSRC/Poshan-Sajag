import { describe, expect, it } from "vitest";
import { ApiError } from "../lib/api/client";
import { isWarmingUp } from "./ui";

describe("server starting", () => {
  it("covers an unreachable or starting API, and nothing else", () => {
    expect(isWarmingUp(new TypeError("Failed to fetch"))).toBe(true);
    expect(isWarmingUp(new ApiError(503, "The server is starting. Try again shortly."))).toBe(true);
    expect(isWarmingUp(new ApiError(503, "API offline (demo switch)"))).toBe(false);
    expect(isWarmingUp(new ApiError(403, "forbidden"))).toBe(false);
  });
});
