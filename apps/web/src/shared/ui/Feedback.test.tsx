import { useQuery } from "@tanstack/react-query";
import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ApiError, json } from "../api/http";
import { keys } from "../api/keys";
import { fakeApi, renderApp } from "../test/render";
import { QueryError } from "./Feedback";

function Things() {
  const { data, error } = useQuery({ queryKey: keys.trash, queryFn: () => json<string>("/api/things") });
  return error ? <QueryError error={error} what="Things" /> : <p>{data}</p>;
}

describe("QueryError", () => {
  it("loads the failed query again on Retry", async () => {
    let up = false;
    fakeApi({ "GET /api/things": () => (up ? { body: "Loaded" } : { status: 500, body: {} }) });
    renderApp(<Things />);
    const retry = await screen.findByRole("button", { name: "Retry" });
    up = true;
    fireEvent.click(retry);
    expect(await screen.findByText("Loaded")).toBeTruthy();
  });

  it("offers no Retry for something that does not exist", () => {
    renderApp(<QueryError error={new ApiError("gone", 404)} what="Task" id={4} />);
    expect(screen.getByRole("heading", { name: "Task not found" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
});
