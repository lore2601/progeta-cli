# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- MCP mode: `progeta mcp` serves the CLI as a stdio MCP server for Claude, Codex, Antigravity,
  Gemini CLI and other clients, with `--read-only`. It needs the new `mcp` extra. See `docs/mcp.md`.
- Remote MCP server: `progeta mcp --http` serves the same tools over HTTP with FastMCP, protected by a
  token or by Google/GitHub sign-in limited to listed accounts. It needs the new `remote` extra; a
  `Dockerfile` is included. See `docs/mcp-remote.md`.

## [0.2.0] - 2026-12-20

### Changed

- Dependency and CI updates (Dependabot).

### Changed

- Absence types and ids are read from the request form of your own Progeta instead of a built-in table (the ids differ per company). `absences types` and `absences request` now need a login.
- The README says plainly that `absences request` has not been tested for real.

### Added

- `absences team`: colleagues' absences from the company holiday plan, filterable by name, day and status.

### Changed

- Personal access tokens are now the recommended login: Progeta accepts them as the `x-api-key` header (verified on the real site), so `--token-header` defaults to `x-api-key`. `auth login --browser` stays as a fallback; its headless renewal did not work on the author's Google Workspace.

### Fixed

- Entries flagged `is_active: false` by Progeta (they all are) were dropped from the totals.
- Chrome is now closed through DevTools instead of SIGTERM, so the Google login is flushed to the profile and headless renewal can work.

## [0.1.0] - 2026-11-01

### Added

- First release: `timesheet month|missing|days|entries`, `absences balance|list|types|request`,
  `config`, `doctor`, `schema`.
- `auth login` (`--browser`, `--cdp`, `--cookie`, `--token`), `status`, `whoami`, `refresh`,
  `keepalive`, `service`, `logout`: Google-SAML login through a dedicated Chrome profile, silent
  headless renewal, keep-alive pings and automatic renewal when a command finds the session
  expired.
- Agent skill (`skills/progeta`) and Claude Code plugin.
