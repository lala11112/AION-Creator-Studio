# Desktop implementation ledger
Plan: docs/superpowers/plans/2026-10-23-desktop.md
Base: 4d2c2b8a9d380cfe1e40c73bb7eeaebef8185325
Ruling: User explicitly requests implementation and chose Pretendard. Build the concrete local app; no redundant approval gate.
Ruling: Electron + frozen Python engine; existing source/exports/data preserved. This is a local PC build using installed subscription CLIs and media tools.
Pre-flight: chat context is text-only and bounded, fontFamily already exists in project style and ASS rendering. Settings are app-global; chat and draft application are project-scoped with document-version conflict checking.
