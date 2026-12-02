# P11 Consumer Studio modernization

Baseline: c8258ff95245e45658ce96fa7e81b2406b60b83e.

LotteryDash is the playslip printing studio, not a container for a separate studio. Default workflow: Research, Prepare, Preview, Print. First launch and empty workspace prioritize guided game setup. Advanced controls use progressive disclosure.

## Initial verified source findings
- main.py: existing tabs and separate game setup, mapping, preview and print entry points; inventory before retirement.
- historical_interactive_dialog.py: _mark_pending disables charts/actions; apply_filters synchronously calls provider. Replace manual apply with debounced asynchronous refresh; disable transfers until matching snapshot is available.
- historical_production_provider.py: repository created per request; preserve read-only access.
- historical_panel_transfer.py: editor state checked after replacement confirmation, but no caller-supplied research freshness check. Add precommit freshness guard before enabling asynchronous research.
- ticket_cost_display.py: timer-driven refresh; migrate to explicit dependency events after auditing editor and project lifecycle signals.

## Implementation order
1. Establish testable reactive request generation and dependency contracts.
2. Protect historical transfers against stale research during nested confirmations.
3. Integrate asynchronous live research with latest-request-wins semantics, retry and teardown.
4. Inventory main-window controls, project activation, mapping, calibration and persistence before consolidating.
5. Build guided setup, readiness and main-window workspaces.
6. Unify visual field editing, mapping, calibration and print preview with separate template geometry and printer correction.
7. Integrate compact calendar, annual timeline and configurable historical charts; describe frequencies, never predictions.
8. Hardware discovery, OCR, reusable profiles, accessibility and consumer acceptance.

## Acceptance
Ordinary field changes require no Apply or Refresh. Derived pricing, preview, validation and readiness stay synchronized. Expensive operations run outside GUI thread; stale results never overwrite current state. Explicit save, approval, destructive confirmation and print remain protected. All existing panels, leading zeros, ordering, QP/VOID, persistence and print alignment regressions must pass. Physical hardware and first-time usability require separate manual acceptance. Identical-digit Combo eligibility remains unverified; do not invent pricing.

This document is an implementation contract, not evidence of completed code or tests. Local scan/map assets are excluded from the published baseline.
