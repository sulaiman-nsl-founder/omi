# Project State Handoff

- **Last updated**: 2026-12-23
- **Fork repository**: `https://github.com/sulaiman-nsl-founder/omi` (fork of `BasedHardware/omi`, MIT License)
- **Local path**: `E:\note-taker-tools\omi` (shallow clone `--depth 1 --single-branch --branch main`, base commit `1544849a`)
- **Active branch**: `setup/cloud-rebrand-ci`
- **Last verified CI run URL**: None yet (workflow authored locally; not pushed yet)

## Exact Inspected Versions (Do Not Guess)
- Flutter: `3.44.5` (`codemagic.yaml`, `.github/workflows/android_internal_build.yml`)
- Java: `21` (Temurin, `jvmToolchain(21)`)
- Gradle: `8.14.2` (`app/android/gradle/wrapper/gradle-wrapper.properties`)
- AGP / Kotlin: `8.11.1` / `2.2.20` (`app/android/settings.gradle`)
- Google Services / Crashlytics Gradle plugins: `4.4.4` / `3.0.8`
- Android SDK: `compileSdkVersion 36`, `targetSdkVersion 36`, `minSdkVersion 29`, `build-tools;36.0.0`, `platforms;android-36`, NDK `28.2.13676358`
- Build flavors (`app/android/app/build.gradle`):
  - `prod`: `applicationId "com.friend.ios"`, `app_name="Omi"`, schemes `omi`, `omi-beta`
  - `dev`: `applicationId "com.friend.ios.dev"`, `app_name="Omi Dev"`, scheme `omi-dev`
- Dart package: `name: omi`, `version: 1.0.543+992` (`app/pubspec.yaml`)
- Key pinned plugins: `flutter_launcher_icons: 0.13.1`, `flutter_native_splash: ^2.4.0`, `flutter_sound: 9.30.0`, `flutter_tts: 4.2.5`, `posthog-android: 3.77.1`, `envied: 1.3.8`
- Local laptop tools: `git 2.51.0.windows.2`, `python 3.9.13`, `gh`, `pyocd 0.47.0` (in `E:\note-taker-tools\.venv\`)

## Completed Items
- [x] Verified laptop workspace (`E:\note-taker-tools\`) and logo (`E:\note-taker-tools\asset\br2.png`, 500×315 RGB PNG, Cavin orange `#EB8923`, black `#000000`, white `#FEFEFE`).
- [x] Shallow-cloned `sulaiman-nsl-founder/omi` (~3.28 GB full history avoided via `--depth 1`).
- [x] Inspected `codemagic.yaml`, `app/pubspec.yaml`, `app/android/build.gradle`, `app/android/settings.gradle`, `app/android/app/build.gradle`, `app/android/gradle/wrapper/gradle-wrapper.properties`, `app/android/app/src/*/AndroidManifest.xml`, `app/assets/`, `app/lib/main.dart`, `app/lib/core/app_shell.dart`, `app/lib/flavors.dart`, `app/lib/ui/omi_theme.dart`, `app/lib/ui/omi_tokens.dart`, `app/lib/env/*`, and `app/test/unit/color_token_guard_test.dart`.
- [x] Created branch `setup/cloud-rebrand-ci`.
- [x] Created scaffolding:
  - `brand/brand.config.json`, `brand/icon.png` (1024×1024 centered inside inner 66% safe zone), `brand/logo_in_app.png`, `brand/ASSETS_CHECKLIST.md`
  - `scripts/apply_brand.py` (validated with `--check` and `--dry-run`)
  - `.github/workflows/build-android.yml`
  - `.agents/skills/rebrand-and-ship/SKILL.md`
  - `AGENTS.md` (fork rules prepended above preserved upstream routing table)
  - `STATE.md`

## Active Task (1 only)
- Review Implementation Plan with user and confirm final `androidPackageId`, `appName` casing (`br2` vs `BR2`), and brand colors before committing/pushing `setup/cloud-rebrand-ci`.

## Next Single Concrete Step
- User confirms `androidPackageId` (currently placeholder `com.example.br2`, `lockPackageId: false`), `appName` casing (`br2`), and whether to commit and push `setup/cloud-rebrand-ci` (then set up GitHub Secrets for Firebase + keystore + `.env`).

## Known Errors & Gotchas
- Upstream repo full history is ~3.28 GB (`size_kb: 3283833`); always use shallow clones locally.
- `app/android/app/src/dev/res/mipmap-*` and `src/prod/res/mipmap-*` override `src/main/res/mipmap-*`; `flutter_launcher_icons` alone only updates `src/main/res/`. CI MUST run `python3 scripts/apply_brand.py --sync-icons-only --require-pillow` afterward.
- `app/android/app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml` includes `<background>`, `<foreground>`, and `<monochrome>`; `apply_brand.py --sync-icons-only` regenerates all three layers so Android 8+/13+ never display the old Omi logo.
- `app/lib/env/env.dart` & `environment_profile.dart` enforce `firebaseProjectId` (`based-hardware` / `based-hardware-dev` / `demo-omi-local`) and `defaultApiBaseUrl` at startup. Custom Firebase + self-hosted backend requires matching `environment_profile.dart` entries before booting the app.
- `app/lib/env/env.dart` ships a default `OMI_KLAVIYO_PUBLIC_API_KEY` (`UF3yF8`); `build-android.yml` overrides it to empty string unless overridden via repo variable.
- `app/setup/release-firebase/` contains Based Hardware's committed public client configs (`based-hardware`). Do NOT call `app/scripts/install_release_firebase_config.sh` in custom fork CI.
- `app/android/app/build.gradle` sets `productFlavors.prod.signingConfig signingConfigs.release`, which reads `CM_KEYSTORE_PATH`, `CM_KEYSTORE_PASSWORD`, `CM_KEY_ALIAS`, `CM_KEY_PASSWORD` when `CI=true`.
- `app/test/unit/color_token_guard_test.dart` fails on new hard-coded colors outside `app/lib/ui/omi_tokens.dart`.
- `asset/br2.png` is 500×315 RGB on opaque `#FEFEFE` white; `apply_brand.py` uses Pillow in CI to knock out uniform near-white background for `herologo.png`, `logo_transparent.png`, and `splash_icon.png` so Flutter `color:` tinting does not render a solid square.
- Verify upstream `.github/workflows/*.yml` on the fork after first push so unneeded upstream workflows do not consume GitHub Actions minutes.

## Decisions Not to Undo
- Keep `name: omi` in `app/pubspec.yaml` unchanged.
- Keep `namespace "com.friend.ios"` and Kotlin/Pigeon package `com.friend.ios` unchanged (`android:appComponentFactory="com.friend.ios.OmiComponentFactory"` depends on it).
- Cloud-only builds (Android APK via GitHub Actions + Phase 5 firmware via `ghcr.io/nrfconnect/sdk-nrf-toolchain:<tag>`, NCS v3.2.0+).
- Keep `lockPackageId: false` ONLY until the user's own Firebase project + `androidPackageId` are finalized, then set `lockPackageId: true` permanently.
- Preserve MIT License (`LICENSE`).
- Keep `E:\note-taker-tools\asset\br2.png` untouched as the original source logo.
