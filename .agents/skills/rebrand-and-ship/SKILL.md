---
name: rebrand-and-ship
description: Rebrand the custom Omi fork (app name, launcher icon, in-app logo, and brand colors) via brand/brand.config.json and ship an updated ARM64 Android APK through GitHub Actions.
---

# Rebrand and Ship

Use this skill whenever the user wants to change the app name, launcher icon, in-app logo, splash background, or brand hex colors and download a fresh Android ARM64 APK.

## Rules

1. Edit **only** `brand/` (`brand/brand.config.json`, `brand/icon.png`, `brand/logo_in_app.png`). Never scatter hard-coded edits across `app/lib/`.
2. **Never rename `name: omi`** in `app/pubspec.yaml`, and never rename `namespace "com.friend.ios"` or Kotlin packages.
3. Once Firebase Auth is configured, keep `"lockPackageId": true` in `brand/brand.config.json` so future name/icon/color updates install cleanly over the existing app without uninstalling or breaking Firebase Auth.
4. **Never run Flutter, Gradle, Android NDK, or Docker locally.** Only run lightweight Python validation (`python scripts/apply_brand.py --check` or `--dry-run`) on the laptop; CI performs the actual asset generation and APK build.

## Steps

1. Update assets if requested:
   - `brand/icon.png`: 1024×1024 square PNG with the artwork centered inside the inner **66% safe zone** (so Android adaptive masks never clip it).
   - `brand/logo_in_app.png`: High-resolution logo PNG (transparent background preferred for clean tinting).
2. Edit `brand/brand.config.json`:
   - `appName` / `devAppName` / `appSlug`
   - `colors.iconBackgroundHex`, `splashBackgroundDarkHex`, `splashBackgroundLightHex`, `accentDarkHex`, `onAccentDarkHex`, `accentLightHex`, `onAccentLightHex`, `surface0DarkHex`, `surface0LightHex`
   - Leave `androidPackageId` / `androidDevPackageId` untouched when `lockPackageId` is `true`.
3. Validate locally (lightweight Python only):
   ```powershell
   python scripts/apply_brand.py --check
   python scripts/apply_brand.py --dry-run
   ```
4. Update `brand/ASSETS_CHECKLIST.md` (if assets changed) and `STATE.md`.
5. Commit changes on a task branch (or `main` when authorized), push to GitHub, and verify `.github/workflows/build-android.yml` completes green:
   - Confirm `apply_brand.py`, `flutter_launcher_icons`, `--sync-icons-only`, `build_runner`, and `flutter build apk --release --split-per-abi --target-platform android-arm64` all pass.
6. Share the rolling `latest-apk` GitHub Release URL (or 3-day Artifact) so the user can download and install the updated APK directly on their Android phone.
7. Update `STATE.md` with the verified CI run URL, commit SHA, and updated brand summary.
