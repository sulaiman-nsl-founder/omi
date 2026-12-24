# Fork Rules — Custom AI Note Taker (`br2` / Seeed Studio XIAO nRF54L15 Sense)

These rules always apply in this forked repository and take precedence over upstream conventions below.

## Hardware & Cloud-Only Build Constraints (STRICT)
- Developer laptop: Intel i5 11th Gen, 8 GB RAM, Windows (~7 GB free on `C:`, ~40 GB free on `E:`).
- **NEVER** ask the user to install Flutter SDK, Android Studio, Android NDK, Gradle, Docker, or nRF Connect SDK locally.
- **ALL** Android ARM64 release APK builds and XIAO nRF54L15 Zephyr firmware builds run exclusively in GitHub Actions (`.github/workflows/`), delivering binaries via rolling GitHub Releases (`latest-apk`) and short-retention Artifacts (`retention-days: 3`).
- The laptop keeps only lightweight tools (Python + `pyocd` inside `E:\note-taker-tools\.venv\`) to flash the XIAO nRF54L15 Sense over USB via its onboard SAMD11 CMSIS-DAP probe (`pyocd flash -t nrf54l <file.hex>`).
- The Android phone downloads and installs APKs directly from GitHub Releases.

## Architecture, Rebranding & Security Rules
- **Upstream & License**: Fork of `BasedHardware/omi` (MIT License). Preserve `LICENSE` and upstream copyright notices.
- **Package Names**: NEVER rename `name: omi` in `app/pubspec.yaml` (breaks `package:omi/...` imports). NEVER rename Android `namespace "com.friend.ios"` or Kotlin/Pigeon package `com.friend.ios` (only flavor `applicationId` changes).
- **Single-Source-of-Truth Rebrand**: Edit only `brand/brand.config.json`, `brand/icon.png` (1024×1024, centered inside inner 66% safe zone), and `brand/logo_in_app.png`. Run `scripts/apply_brand.py` + `flutter_launcher_icons` + `scripts/apply_brand.py --sync-icons-only` in CI (see `.agents/skills/rebrand-and-ship/SKILL.md`).
- **Lock Package ID**: Flip `"lockPackageId": true` in `brand/brand.config.json` once Firebase is configured so future icon/name/color updates install over the existing APK without uninstalling or breaking Firebase Auth.
- **Minimal UI Diffs**: Keep rebrand diffs isolated to `app/lib/ui/omi_tokens.dart` (respects `color_token_guard_test.dart`), `app/lib/flavors.dart`, `app/android/app/build.gradle`, `install.xml`, splash styles, logos, and stripping `h.omi.me` / `try.omi.me` deep links so upstream merges stay simple.
- **Backend / Auth**: Custom package ID + Firebase project CANNOT use Omi's hosted APIs (`https://api.omiapi.com/` or `https://api.omi.me/`) — Firebase ID tokens fail with 401 Unauthorized. Use a self-hosted/dev Firebase + backend config (and align `app/lib/env/environment_profile.dart`) or on-device/custom Whisper transcription.
- **Secrets**: NEVER commit `.env`, `.dev.env`, API keys, custom `google-services.json`, `GoogleService-Info.plist`, or `.jks` keystores. Decode them from Base64 GitHub Repository Secrets in CI only. Do NOT run upstream's `app/scripts/install_release_firebase_config.sh` for a custom package ID (it installs Based Hardware's `based-hardware` configs).
- **Firmware Target (Phase 5)**: Seeed Studio XIAO nRF54L15 Sense (`xiao_nrf54l15/nrf54l15/cpuapp`, NCS v3.2.0+, onboard PDM mic + SAMD11 CMSIS-DAP probe, no UF2 bootloader). Match Omi's BLE Audio Service UUID `19B10000-E8F2-537E-4F6C-D104768A1214` (Audio char `19B10001-...`, Codec char `19B10002-...`, 3-byte header: 2-byte LE packet_number + 1-byte fragment index) or customize discovery in `app/lib/services/devices/connectors/device_connection.dart`.

## Session Continuity (MANDATORY)
- Read `STATE.md` at the start of every session.
- **Update `STATE.md` after every completed task** with last updated date, branch, last verified CI run URL, completed items, 1 active task, next single concrete step, known errors/gotchas, and decisions not to undo.
- Use `.agents/skills/` for reusable agent skills — do NOT use legacy `.agents/workflows/`.

---

# Upstream Omi agent guide

Read the guide for the area you are changing. `CLAUDE.md` points here.

## Routes

| Working on | Read |
|---|---|
| Backend | `backend/AGENTS.md` |
| Backend capture, Finish, conversations v3, Home | `backend/testing/pipeline_lab/README.md`; run `python -m testing.pipeline_lab affected` |
| Flutter app | `app/AGENTS.md` |
| macOS desktop | `desktop/macos/AGENTS.md` |
| Windows/Linux desktop | `desktop/windows/AGENTS.md` |
| Web app / admin | `web/app/AGENTS.md` / `web/admin/AGENTS.md` |
| Firmware | `omi/firmware/AGENTS.md` |
| CI / deployment workflows | `.github/AGENTS.md` |
| Mobile release, OTA (Shorebird) patches | `.github/agent-docs/mobile-release-process.md` |
| Public documentation | `docs/AGENTS.md` |
| Product behavior / UI | `PRODUCT.md`, `product/invariants/`; macOS UI: `desktop/macos/docs/ux-contract.md` |
| Shared client behavior | `contracts/parity/README.md` |
| Released-client compatibility | `contracts/client-compat/` |
| Fallbacks / fail-open paths | `.github/agent-docs/fallback-telemetry.md` |
| Plan catalog | `.github/agent-docs/plan-catalog.md` |
| App E2E | `app/e2e/SKILL.md`, `desktop/macos/e2e/SKILL.md` |
| Cursor Cloud environment | `.cursor/cloud-agent-environment.md` |
| Contributions / PR requirements | `docs/doc/developer/Contribution.mdx` |
| Failure-class classification | `product/failure-classes.md`, `scripts/failure-class` |
| Formatting | `.github/agent-docs/formatting.md` |
| Agent documentation / new checks | `.github/agent-docs/doc-maintenance.md` |

## Repository conventions

- Use a task worktree based on current `origin/main`. `make setup` installs the repository hooks, including staged-file formatting. Keep Git identity in the user's configuration; temporary test identities use `git -c`.
- Push PR branches to `BasedHardware/omi`, never the personal fork `Git-on-my-level/omi` (the `pr-head-repo` check fails those PRs); security fixes go to the private `omi-ghsa-*` advisory repos.
- Upstream `main` changes land through PRs with merge commits, never squash or direct pushes. When a merge is authorized, submit the reviewed head to the merge queue with `gh pr merge <PR> --match-head-commit <SHA>`. If admission is waiting on CI, track required checks with `gh pr checks <PR> --required` and retry once eligible.
- macOS development uses dev or `omi-*` named bundles. Do not stop or replace the production Omi or Omi Beta apps; bundle details and commands live in the macOS guide.
- Migrate in-tree callers together rather than preserving retired APIs with compatibility wrappers. Released clients follow the compatibility contracts above.
- Run the component's documented verification and `make preflight`. For PR metadata, start with `scripts/pr-preflight --suggest`, then validate the draft with `scripts/pr-preflight --pr-body-file <file>`. These tools identify required invariant citations and failure-class declarations.

Keep this file a router. Add repository-specific facts at their owning guide; omit generic agent behavior and duplicated procedures. Size budgets live in `.github/scripts/check_agents_md_lean.py`.
