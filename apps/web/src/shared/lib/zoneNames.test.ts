import { expect, it } from "vitest";
import { matching, zoneToday } from "./zoneNames";

it("knows a zone by its name of today and by its old one", () => {
  expect(zoneToday("Asia/Saigon")).toBe("Asia/Ho_Chi_Minh");
  expect(zoneToday("Europe/Paris")).toBe("Europe/Paris");
  expect(matching(["Asia/Ho_Chi_Minh", "Europe/Paris"], "saigon")).toEqual(["Asia/Ho_Chi_Minh"]);
});
