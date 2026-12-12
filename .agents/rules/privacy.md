---
trigger: model_decision
description: "Use when touching applications, reviews, reveals, messaging or anything that shows a candidate's identity."
---
# Privacy and consent invariants

- Identity is released only after `reveals[id].status == "REVEALED"` with both consent timestamps set,
  and the application is still live. Enforce on the server.
- Chat access is resolved from the application and company membership on every read and send, not
  cached in the client. A company switch must drop access immediately.
- Withdrawn applications cancel pending reveals and interviews and close chat.
- Supplemental links and files stay hidden during blind review.
- Proof Cards never carry the hiring outcome, and recipients never see the other candidates.
- No email, name, school or employer may appear in review data before reveal. Add a test when you
  change anything along that path.
