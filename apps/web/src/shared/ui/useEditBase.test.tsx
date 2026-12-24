import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useEditBase } from "./useEditBase";

function setup(edited: boolean) {
  const onTake = vi.fn<(value: string) => void>();
  const hook = renderHook(
    ({ latest }) => useEditBase({ latest, equal: (a, b) => a === b, edited: () => edited, onTake }),
    { initialProps: { latest: "v1" } },
  );
  return { ...hook, onTake };
}

describe("useEditBase", () => {
  it("takes a new value at once while nothing is edited", () => {
    const { result, rerender, onTake } = setup(false);
    rerender({ latest: "v2" });
    expect(result.current.base).toBe("v2");
    expect(result.current.stale).toBe(false);
    expect(onTake).toHaveBeenCalledWith("v2");
  });

  it("keeps the edit's base when a new value comes during an edit, and says it is stale until taken", () => {
    const { result, rerender, onTake } = setup(true);
    rerender({ latest: "v2" });
    expect(result.current.base).toBe("v1");
    expect(result.current.stale).toBe(true);
    expect(onTake).not.toHaveBeenCalled();
    act(() => result.current.take("v2"));
    expect(result.current).toMatchObject({ base: "v2", stale: false });
  });

  it("is not stale when the value comes back as the one just saved", () => {
    const { result, rerender } = setup(true);
    act(() => result.current.take("saved"));
    // The page had the old value until its refetch: neither is someone else's change.
    rerender({ latest: "v1" });
    rerender({ latest: "saved" });
    expect(result.current).toMatchObject({ base: "saved", stale: false });
  });
});
