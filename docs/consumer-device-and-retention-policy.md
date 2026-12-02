# Device management and recoverable deletion

## Device setup
Provide a global Printers & scanners workspace independent of active project.
Discover CUPS queues and SANE devices asynchronously. Distinguish missing tools,
failed discovery, unavailable devices and successful discovery. Never silently
change OS defaults or install drivers. Future native setup must include saved
device profiles, media and resolution selection, scan preview/import, explicit
test printing and per-printer calibration. Preserve existing calibration.

## Retention policy
All user-managed projects, ticket collections, templates, scans, mappings,
device profiles and calibration profiles must support recoverable archiving.
Do not expose permanent deletion or automatic retention expiry. Archive
metadata must record original identity, timestamp and restoration information.
Archived objects are excluded from ordinary selection lists. Restoration must
preserve identity and relationships and detect naming conflicts. Referenced
assets must remain readable by existing projects; never unlink shared files
as a side effect of archiving. Do not archive external original files, system
drivers, source code or database migration files. Keep archive and restore
transactional and backend-specific. Reuse existing project lifecycle service
where supported. No migration or filesystem deletion is authorized by this
policy document alone.

## Acceptance
Verify archive, restart, restore, conflict handling, shared references and
rollback on failure for both JSON and PostgreSQL. Verify discovery on real
hardware separately from simulated subprocess tests.
