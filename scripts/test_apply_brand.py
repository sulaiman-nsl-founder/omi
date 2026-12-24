#!/usr/bin/env python3
"""Black-box acceptance tests for brand config, scripts/apply_brand.py, and build-android.yml."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import PIL  # noqa: F401
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
BRAND_CONFIG = REPO_ROOT / "brand" / "brand.config.json"
APPLY_BRAND = REPO_ROOT / "scripts" / "apply_brand.py"
WORKFLOW_FILE = REPO_ROOT / ".github" / "workflows" / "build-android.yml"

TARGET_RELATIVE_FILES = [
    "scripts/apply_brand.py",
    "brand/brand.config.json",
    "brand/icon.png",
    "brand/logo_in_app.png",
    "app/android/app/build.gradle",
    "app/lib/flavors.dart",
    "app/lib/ui/omi_tokens.dart",
    "app/android/app/src/main/res/values/install.xml",
    "app/android/app/src/main/res/values-v31/styles.xml",
    "app/android/app/src/main/res/values-night-v31/styles.xml",
    "app/android/app/src/main/AndroidManifest.xml",
    "app/android/app/src/dev/AndroidManifest.xml",
    "app/android/app/src/prod/AndroidManifest.xml",
    "app/android/app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml",
    "app/pubspec.yaml",
]

MIPMAP_DENSITIES = (
    "mipmap-mdpi",
    "mipmap-hdpi",
    "mipmap-xhdpi",
    "mipmap-xxhdpi",
    "mipmap-xxxhdpi",
)

PROD_SECRETS = (
    "ANDROID_KEYSTORE_BASE64",
    "KEYSTORE_PASSWORD",
    "KEY_ALIAS",
    "KEY_PASSWORD",
    "GOOGLE_SERVICES_PROD_JSON_BASE64",
    "FIREBASE_OPTIONS_PROD_DART_BASE64",
)


def _find_pil_python() -> str | None:
    if HAS_PIL:
        return sys.executable
    for candidate in ("python", "python3"):
        exe = shutil.which(candidate)
        if not exe:
            continue
        probe = subprocess.run(
            [exe, "-c", "import PIL"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if probe.returncode == 0:
            return exe
    return None


def _copy_workspace_fixture(tmp_root: Path) -> None:
    for rel in TARGET_RELATIVE_FILES:
        src = REPO_ROOT / rel
        dst = tmp_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    (tmp_root / "app" / "assets" / "images").mkdir(parents=True, exist_ok=True)

    res_main = REPO_ROOT / "app" / "android" / "app" / "src" / "main" / "res"
    tmp_res_main = tmp_root / "app" / "android" / "app" / "src" / "main" / "res"
    for density in MIPMAP_DENSITIES:
        src_dir = res_main / density
        dst_dir = tmp_res_main / density
        dst_dir.mkdir(parents=True, exist_ok=True)
        for png in src_dir.glob("*.png"):
            shutil.copy2(png, dst_dir / png.name)

    for flavor in ("prod", "dev"):
        for density in MIPMAP_DENSITIES:
            (tmp_root / "app" / "android" / "app" / "src" / flavor / "res" / density).mkdir(
                parents=True, exist_ok=True
            )

    for pattern in (
        "drawable-*/splash_icon.png",
        "drawable-night-*/splash_icon.png",
        "drawable-*/android12splash.png",
        "drawable-night-*/android12splash.png",
    ):
        for png in res_main.glob(pattern):
            rel = png.relative_to(REPO_ROOT)
            dst = tmp_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(png, dst)


def _run_apply_brand(
    workspace_root: Path,
    *args: str,
    python_exe: str = sys.executable,
) -> subprocess.CompletedProcess[str]:
    script = workspace_root / "scripts" / "apply_brand.py"
    return subprocess.run(
        [python_exe, str(script), *args],
        cwd=str(workspace_root),
        capture_output=True,
        text=True,
        check=False,
    )


class BrandConfigTests(unittest.TestCase):
    def test_brand_config_matches_phase1_decisions(self) -> None:
        cfg = json.loads(BRAND_CONFIG.read_text(encoding="utf-8"))
        self.assertEqual(cfg["appName"], "br2")
        self.assertEqual(cfg["devAppName"], "br2 Dev")
        self.assertEqual(cfg["appSlug"], "br2")
        self.assertEqual(cfg["androidPackageId"], "com.example.br2")
        self.assertEqual(cfg["androidDevPackageId"], "com.example.br2.dev")
        self.assertIs(cfg["lockPackageId"], False)
        self.assertIs(cfg["stripOmiDeepLinks"], True)

        colors = cfg["colors"]
        self.assertEqual(colors["splashAccentHex"], "#EB8923")
        self.assertEqual(colors["accentDarkHex"], "#FFFFFF")
        self.assertEqual(colors["accentLightHex"], "#000000")
        self.assertEqual(colors["onAccentDarkHex"], "#000000")
        self.assertEqual(colors["onAccentLightHex"], "#FFFFFF")
        self.assertEqual(colors["surface0DarkHex"], "#000000")
        self.assertEqual(colors["splashBackgroundDarkHex"], "#000000")
        self.assertEqual(colors["iconBackgroundHex"], "#FFFFFF")
        self.assertEqual(colors["splashBackgroundLightHex"], "#FFFFFF")
        self.assertEqual(colors["surface0LightHex"], "#F2F2F7")

        self.assertTrue((REPO_ROOT / cfg["iconPath"]).is_file())
        self.assertTrue((REPO_ROOT / cfg["logoInAppPath"]).is_file())

    def test_repo_check_and_dry_run_exit_zero(self) -> None:
        check_res = _run_apply_brand(REPO_ROOT, "--check")
        self.assertEqual(check_res.returncode, 0, check_res.stdout + check_res.stderr)
        self.assertIn("OK:", check_res.stdout)

        dry_res = _run_apply_brand(REPO_ROOT, "--dry-run")
        self.assertEqual(dry_res.returncode, 0, dry_res.stdout + dry_res.stderr)
        self.assertIn("DRY-RUN:", dry_res.stdout)


class ApplyBrandBehaviorTests(unittest.TestCase):
    def test_apply_brand_updates_targets_and_preserves_invariants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            _copy_workspace_fixture(tmp_root)

            res = _run_apply_brand(tmp_root)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("APPLIED:", res.stdout)

            gradle = (tmp_root / "app/android/app/build.gradle").read_text(encoding="utf-8")
            self.assertIn('namespace "com.friend.ios"', gradle)
            self.assertRegex(
                gradle,
                r'prod\s*\{[^}]*applicationId\s+"com\.example\.br2"[^}]*resValue\s+"string",\s*"app_name",\s*"br2"',
            )
            self.assertRegex(
                gradle,
                r'dev\s*\{[^}]*applicationId\s+"com\.example\.br2\.dev"[^}]*resValue\s+"string",\s*"app_name",\s*"br2 Dev"',
            )

            flavors = (tmp_root / "app/lib/flavors.dart").read_text(encoding="utf-8")
            self.assertRegex(flavors, r"case Environment\.prod:\s*return 'br2';")
            self.assertRegex(flavors, r"case Environment\.dev:\s*return 'br2 Dev';")

            tokens = (tmp_root / "app/lib/ui/omi_tokens.dart").read_text(encoding="utf-8")
            dark_match = re.search(r"static const dark = OmiPalette\((.*?)\n\s*\);", tokens, re.DOTALL)
            light_match = re.search(r"static const light = OmiPalette\((.*?)\n\s*\);", tokens, re.DOTALL)
            self.assertIsNotNone(dark_match)
            self.assertIsNotNone(light_match)
            dark_body = dark_match.group(1)
            light_body = light_match.group(1)
            for expected in (
                "surface0: Color(0xFF000000)",
                "accent: Color(0xFFFFFFFF)",
                "onAccent: Color(0xFF000000)",
                "live: Color(0xFFFFFFFF)",
            ):
                self.assertIn(expected, dark_body)
            for expected in (
                "surface0: Color(0xFFF2F2F7)",
                "accent: Color(0xFF000000)",
                "onAccent: Color(0xFFFFFFFF)",
                "live: Color(0xFF000000)",
            ):
                self.assertIn(expected, light_body)

            install_xml = (tmp_root / "app/android/app/src/main/res/values/install.xml").read_text(
                encoding="utf-8"
            )
            self.assertIn("Part of br2 is missing. Reinstall br2 from the latest release.", install_xml)

            light_styles = (tmp_root / "app/android/app/src/main/res/values-v31/styles.xml").read_text(
                encoding="utf-8"
            )
            dark_styles = (
                tmp_root / "app/android/app/src/main/res/values-night-v31/styles.xml"
            ).read_text(encoding="utf-8")
            self.assertIn(
                '<item name="android:windowSplashScreenBackground">#FFFFFF</item>',
                light_styles,
            )
            self.assertIn(
                '<item name="android:windowSplashScreenBackground">#000000</item>',
                dark_styles,
            )

            main_manifest = (tmp_root / "app/android/app/src/main/AndroidManifest.xml").read_text(
                encoding="utf-8"
            )
            self.assertNotIn('android:host="h.omi.me"', main_manifest)
            self.assertNotIn('android:host="try.omi.me"', main_manifest)
            self.assertIn("android.intent.action.MAIN", main_manifest)

            dev_manifest = (tmp_root / "app/android/app/src/dev/AndroidManifest.xml").read_text(
                encoding="utf-8"
            )
            prod_manifest = (tmp_root / "app/android/app/src/prod/AndroidManifest.xml").read_text(
                encoding="utf-8"
            )
            self.assertIn('android:scheme="omi-dev"', dev_manifest)
            self.assertIn('android:scheme="omi"', prod_manifest)
            self.assertIn('android:scheme="omi-beta"', prod_manifest)

            pubspec = (tmp_root / "app/pubspec.yaml").read_text(encoding="utf-8")
            self.assertRegex(pubspec, r"^name:\s*omi\b")
            self.assertIn('image_path: "assets/images/app_launcher_icon.png"', pubspec)
            self.assertIn('adaptive_icon_background: "#FFFFFF"', pubspec)
            self.assertIn('adaptive_icon_foreground: "assets/images/app_launcher_icon.png"', pubspec)

            for asset_name in ("app_launcher_icon.png", "herologo.png", "logo_transparent.png", "splash_icon.png"):
                self.assertTrue((tmp_root / "app/assets/images" / asset_name).is_file())

    def test_dark_mode_logo_brightens_neutral_ink_and_preserves_orange(self) -> None:
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        try:
            import apply_brand as ab
        finally:
            sys.path.pop(0)
        if ab.Image is None:
            self.skipTest("Pillow not installed")
        img = ab.Image.new("RGBA", (3, 1))
        img.putpixel((0, 0), (4, 4, 4, 255))       # dark neutral ink -> white
        img.putpixel((1, 0), (0xEB, 0x89, 0x23, 255))  # Cavin orange -> unchanged
        img.putpixel((2, 0), (255, 255, 255, 0))   # transparent -> unchanged
        out = ab.make_dark_mode_logo(img)
        self.assertEqual(out.getpixel((0, 0)), (255, 255, 255, 255))
        self.assertEqual(out.getpixel((1, 0)), (0xEB, 0x89, 0x23, 255))
        self.assertEqual(out.getpixel((2, 0)), (255, 255, 255, 0))

    def test_lock_package_id_refuses_changing_application_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            _copy_workspace_fixture(tmp_root)

            cfg_path = tmp_root / "brand/brand.config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["lockPackageId"] = True
            cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

            gradle_path = tmp_root / "app/android/app/build.gradle"
            before_gradle = gradle_path.read_text(encoding="utf-8")
            self.assertIn('applicationId "com.friend.ios"', before_gradle)

            check_res = _run_apply_brand(tmp_root, "--check")
            self.assertNotEqual(check_res.returncode, 0)
            self.assertIn("lockPackageId", check_res.stderr + check_res.stdout)

            apply_res = _run_apply_brand(tmp_root)
            self.assertNotEqual(apply_res.returncode, 0)
            self.assertIn("lockPackageId", apply_res.stderr + apply_res.stdout)
            self.assertEqual(gradle_path.read_text(encoding="utf-8"), before_gradle)

    def test_sync_icons_only_copies_flavor_mipmaps_and_restores_adaptive_xml(self) -> None:
        pil_python = _find_pil_python() or sys.executable
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            _copy_workspace_fixture(tmp_root)

            res_main = tmp_root / "app/android/app/src/main/res"
            anydpi_xml = res_main / "mipmap-anydpi-v26/ic_launcher.xml"
            anydpi_xml.write_text(
                '<?xml version="1.0" encoding="utf-8"?>\n'
                '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
                '  <background android:drawable="@color/ic_launcher_background"/>\n'
                '  <foreground android:drawable="@drawable/ic_launcher_foreground"/>\n'
                "</adaptive-icon>\n",
                encoding="utf-8",
            )

            # Seed a drawable-*/ic_launcher_foreground.png as flutter_launcher_icons 0.13.1 can create.
            drawable_fg = res_main / "drawable-hdpi/ic_launcher_foreground.png"
            drawable_fg.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tmp_root / "brand/icon.png", drawable_fg)
            original_drawable_fg_bytes = drawable_fg.read_bytes()

            args = ["--sync-icons-only"]
            if pil_python != sys.executable or HAS_PIL:
                args.append("--require-pillow")

            res = _run_apply_brand(tmp_root, *args, python_exe=pil_python)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

            for density in MIPMAP_DENSITIES:
                main_icon = (res_main / density / "ic_launcher.png").read_bytes()
                for flavor in ("prod", "dev"):
                    flavor_icon = (
                        tmp_root / "app/android/app/src" / flavor / "res" / density / "ic_launcher.png"
                    )
                    self.assertTrue(flavor_icon.is_file(), f"Missing {flavor_icon}")
                    self.assertEqual(flavor_icon.read_bytes(), main_icon)

            restored_xml = anydpi_xml.read_text(encoding="utf-8")
            self.assertIn("@mipmap/ic_launcher_background", restored_xml)
            self.assertIn("@mipmap/ic_launcher_foreground", restored_xml)
            self.assertIn("@mipmap/ic_launcher_monochrome", restored_xml)

            if pil_python != sys.executable or HAS_PIL:
                self.assertNotEqual(drawable_fg.read_bytes(), original_drawable_fg_bytes)


class BuildAndroidWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = WORKFLOW_FILE.read_text(encoding="utf-8")
        cls.doc = yaml.safe_load(cls.raw)
        cls.triggers = cls.doc.get("on") if "on" in cls.doc else cls.doc.get(True)
        cls.job = cls.doc["jobs"]["build-android-arm64"]
        cls.steps = cls.job["steps"]

    def _find_step_index(self, predicate) -> int:
        for idx, step in enumerate(self.steps):
            if predicate(step):
                return idx
        self.fail("Expected workflow step not found")

    def test_triggers_and_flavor_publish_defaults(self) -> None:
        self.assertIsInstance(self.triggers, dict)
        self.assertIn("pull_request", self.triggers)
        self.assertIn("push", self.triggers)
        self.assertIn("workflow_dispatch", self.triggers)

        dispatch_inputs = self.triggers["workflow_dispatch"]["inputs"]
        self.assertEqual(dispatch_inputs["flavor"]["default"], "dev")
        self.assertEqual(set(dispatch_inputs["flavor"]["options"]), {"dev", "prod"})
        self.assertIs(dispatch_inputs["publish_release"]["default"], False)

        # Ensure pull_request never defaults to prod or PUBLISH_RELEASE=true, and push gates prod on all 6 secrets.
        self.assertNotRegex(
            json.dumps(self.job.get("env", {})),
            r"FLAVOR.*\|\|\s*'prod'",
        )
        self.assertNotRegex(
            json.dumps(self.job.get("env", {})),
            r"PUBLISH_RELEASE.*\|\|\s*'true'",
        )

        # Locate the flavor/publish setup step and verify PR, dispatch, and push rules.
        setup_step = next(
            (
                s
                for s in self.steps
                if "GITHUB_ENV" in (s.get("run") or "")
                and "FLAVOR=" in (s.get("run") or "")
                and "PUBLISH_RELEASE=" in (s.get("run") or "")
            ),
            None,
        )
        self.assertIsNotNone(setup_step, "Expected an early step computing FLAVOR and PUBLISH_RELEASE into $GITHUB_ENV")
        setup_env = setup_step.get("env") or {}
        setup_run = setup_step.get("run") or ""
        setup_blob = json.dumps(setup_env) + "\n" + setup_run
        for secret_name in PROD_SECRETS:
            self.assertIn(secret_name, setup_blob)
        self.assertIn("pull_request", setup_run)
        self.assertIn("workflow_dispatch", setup_run)
        self.assertIn("dev", setup_run)
        self.assertIn("prod", setup_run)
        self.assertIn("false", setup_run)
        self.assertIn("true", setup_run)

    def test_java_gradle_ndk_and_cache_ordering(self) -> None:
        java_idx = self._find_step_index(lambda s: str(s.get("uses", "")).startswith("actions/setup-java@"))
        java_step = self.steps[java_idx]
        self.assertTrue(str(java_step["uses"]).startswith("actions/setup-java@v5"))
        self.assertNotIn("cache", java_step.get("with", {}))
        self.assertNotIn("cache-dependency-path", java_step.get("with", {}))

        gradle_idx = self._find_step_index(
            lambda s: str(s.get("uses", "")).startswith("gradle/actions/setup-gradle@")
        )
        gradle_step = self.steps[gradle_idx]
        self.assertTrue(str(gradle_step["uses"]).startswith("gradle/actions/setup-gradle@v6"))
        self.assertEqual(gradle_step["with"].get("cache-provider"), "basic")
        self.assertIs(gradle_step["with"].get("cache-read-only"), False)

        mirror_idx = self._find_step_index(
            lambda s: "maven-central-mirror.init.gradle" in (s.get("run") or "")
        )
        wrapper_idx = self._find_step_index(
            lambda s: "install_gradle_wrapper_distribution.py" in (s.get("run") or "")
        )
        ndk_idx = self._find_step_index(
            lambda s: "install_android_ndk.py" in (s.get("run") or "")
        )

        self.assertLess(gradle_idx, mirror_idx)
        self.assertLess(gradle_idx, wrapper_idx)
        self.assertLess(gradle_idx, ndk_idx)

        ndk_run = self.steps[ndk_idx].get("run") or ""
        self.assertIn("28.2.13676358", ndk_run)
        sdk_blob = "\n".join(s.get("run") or "" for s in self.steps)
        self.assertIn("build-tools;36.0.0", sdk_blob)
        self.assertIn("platforms;android-36", sdk_blob)

    def test_dev_smoke_keystore_firebase_guard_and_release_gate(self) -> None:
        brand_step = next((s for s in self.steps if s.get("id") == "brand"), None)
        self.assertIsNotNone(brand_step)
        self.assertIn("app_dev_pkg", brand_step.get("run") or "")

        decode_step = next(
            (s for s in self.steps if "CM_KEYSTORE_PATH" in (s.get("run") or "")),
            None,
        )
        self.assertIsNotNone(decode_step)
        decode_run = decode_step.get("run") or ""
        self.assertIn("app/setup/prebuilt/debug.keystore", decode_run)
        self.assertIn("app/android/app/src/dev/google-services.json", decode_run)
        self.assertIn("APP_DEV_PKG", decode_run)
        self.assertIn("firebase_options_local.dart", decode_run)
        self.assertIn("firebase_options_prod.dart", decode_run)
        self.assertIn("firebase_options_dev.dart", decode_run)

        guard_step = next(
            (s for s in self.steps if "color_token_guard_test.dart" in (s.get("run") or "")),
            None,
        )
        self.assertIsNotNone(guard_step)
        self.assertIn("flutter test", guard_step.get("run") or "")

        release_step = next(
            (s for s in self.steps if str(s.get("uses", "")).startswith("softprops/action-gh-release@")),
            None,
        )
        self.assertIsNotNone(release_step)
        self.assertTrue(str(release_step["uses"]).startswith("softprops/action-gh-release@v3"))
        self.assertEqual(
            release_step.get("if"),
            "github.event_name != 'pull_request' && env.PUBLISH_RELEASE == 'true'",
        )


if __name__ == "__main__":
    unittest.main()
