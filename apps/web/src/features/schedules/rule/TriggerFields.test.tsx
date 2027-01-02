import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { Rule } from "../types";
import { FixedTriggerFields } from "./TriggerFields";

it("changes the time zone of a rule", () => {
  const change = vi.fn();
  render(<FixedTriggerFields value={{ trigger: "fixed", timezone: "UTC" } as Rule} onChange={change} />);
  const zone = screen.getByRole("combobox", { name: "Time zone" });
  fireEvent.change(zone, { target: { value: "new york" } });
  fireEvent.keyDown(zone, { key: "Enter" });
  expect(change).toHaveBeenCalledWith({ trigger: "fixed", timezone: "America/New_York" });
});
