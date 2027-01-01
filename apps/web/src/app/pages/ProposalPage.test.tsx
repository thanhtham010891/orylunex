import { screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { makeDetail, makeProposal } from "../../features/proposals/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ProposalPage } from "./ProposalPage";

it("shows a decision that an agent's text names, also once it was answered", async () => {
  const decided_by = { id: 1, name: "Lan", kind: "human" } as const;
  fakeApi({
    "GET /api/projects": () => [{ id: 3, name: "Shop", color: "blue" }],
    "GET /api/proposals/4": () => makeDetail(makeProposal({ id: 4, state: "applied", decided_by })),
  });
  renderApp(<ProposalPage />, { route: "/proposals/4", path: "/proposals/:proposalId" });
  expect(await screen.findByText("Approved by Lan")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Shop" }).getAttribute("href")).toBe("/projects/3");
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
});
