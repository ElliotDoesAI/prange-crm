import assert from "node:assert/strict";
import test from "node:test";
import {
  incomingCounts,
  outgoingEdges,
} from "../src/components/automation/workflow-graph-layout.ts";
import {
  callerPinnedOrgId,
  shouldRetryOrgDeactivated,
} from "../src/lib/contacts-api-retry.ts";
import {
  safeCalendarsReturn,
  isSafeHttpUrl,
} from "../src/lib/scheduling-view.ts";
import { needsMfaStep } from "../src/lib/mfa.ts";

test("workspace-pinned contact requests cannot switch organizations on retry", () => {
  const pinnedOrgId = callerPinnedOrgId({ "X-Org-Id": "sample-team" });
  const failure = {
    alreadyRetried: false,
    status: 403,
    body: "org_deactivated",
    method: "GET",
  };
  assert.equal(shouldRetryOrgDeactivated({ ...failure, pinnedOrgId }), false);
  assert.equal(
    shouldRetryOrgDeactivated({ ...failure, pinnedOrgId: null }),
    true,
  );
  assert.equal(
    shouldRetryOrgDeactivated({
      ...failure,
      method: "POST",
      pinnedOrgId: null,
    }),
    false,
  );
});

test("workflow branches preserve the fallback path and converge on one task", () => {
  const choice = {
    id: "sample-choice",
    type: "if_else",
    segments: [{ label: "Booked", next: "sample-task" }],
    default_next: "sample-wait",
  };
  const wait = { id: "sample-wait", type: "delay", next: "sample-task" };
  assert.deepEqual(
    outgoingEdges(choice).map((edge) => edge.to),
    ["sample-task", "sample-wait"],
  );
  assert.equal(incomingCounts({ choice, wait })["sample-task"], 2);
});

test("calendar return links stay inside the calendar and public redirects use web URLs", () => {
  assert.equal(
    safeCalendarsReturn("/dashboard/calendars"),
    "/dashboard/calendars",
  );
  assert.equal(safeCalendarsReturn("https://example.com"), null);
  assert.equal(isSafeHttpUrl("mailto:support@example.com"), null);
  assert.equal(
    isSafeHttpUrl("https://example.com/thanks"),
    "https://example.com/thanks",
  );
});

test("a step-up is required only when a verified second factor is still outstanding", () => {
  assert.equal(needsMfaStep("aal1", "aal2"), true);
  assert.equal(needsMfaStep("aal2", "aal2"), false);
  assert.equal(needsMfaStep("aal1", "aal1"), false);
});
