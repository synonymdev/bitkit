import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import manage


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        root = patch.object(manage, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)
        manage.initialize(215, 208)

    def contents(self, name):
        return (self.root / name / "release.json").read_bytes()

    def freeze(self):
        manage.freeze("2027-01-10T12:00:00Z", "2027-01-11T12:00:00Z")

    def test_skip_release_then_update_only_ios(self):
        self.freeze()
        shared = self.contents("ios")
        android = self.contents("android")
        legacy = json.loads(shared)["platforms"]
        native = json.loads(android)["platforms"]
        self.assertEqual(native, {"ios": None, "android": legacy["android"]})
        for name, old_build, cutoff in (("ios", 209, 215), ("android", 202, 208)):
            entry = legacy[name]
            self.assertEqual(set(entry), {"version", "buildNumber", "notes", "pub_date", "url", "critical"})
            self.assertEqual(entry["version"], "v3.3.0")
            self.assertEqual(entry["buildNumber"], cutoff)
            self.assertEqual(entry["url"], manage.STORES[name])
            for installed in (161, old_build):
                self.assertTrue(entry["critical"] and installed < entry["buildNumber"])

        before = manage.read_v2()
        manage.update("ios", version="3.3.1", build=216)
        after = manage.read_v2()
        self.assertEqual(after["android"], before["android"])
        self.assertEqual(after["ios"], {"version": "3.3.1", "buildNumber": 216, "minimumSupportedBuild": 215})
        self.assertEqual(self.contents("ios"), shared)
        self.assertEqual(self.contents("android"), android)
        with self.assertRaises(ValueError):
            self.freeze()
        with self.assertRaises(ValueError):
            manage.initialize(215, 208)

    def test_raise_and_roll_back_android_minimum_independently(self):
        ios = manage.read_v2()["ios"]
        manage.update("android", "3.3.1", 209)
        previous = self.contents("v2")
        manage.update("android", minimum=209)
        self.assertEqual(manage.read_v2()["android"]["minimumSupportedBuild"], 209)
        self.assertEqual(manage.read_v2()["ios"], ios)
        manage.update("android", minimum=208)
        self.assertEqual(self.contents("v2"), previous)

    def test_invalid_changes_leave_last_good_policy_intact(self):
        previous = self.contents("v2")
        for minimum in (0, -1, 216, True, 1.5, "200"):
            with self.subTest(minimum=minimum), self.assertRaises(ValueError):
                manage.update("ios", minimum=minimum)
        for version, build in (("3.3.1", None), (None, 216), ("", 216), ("3.2.1", 209), ("3.3.1", 2**31)):
            with self.subTest(build=build), self.assertRaises(ValueError):
                manage.update("ios", version=version, build=build)
        self.assertEqual(self.contents("v2"), previous)

    def test_reject_invalid_v2_root_before_verification(self):
        extra = {"platforms": manage.read_v2(), "minimumSupportedBuild": 215}
        for data in (extra, {}, []):
            with self.subTest(data=data), patch.object(manage, "urlopen") as fetch:
                (self.root / "v2/release.json").write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    manage.read_v2()
                with self.assertRaises(ValueError):
                    manage.verify()
                fetch.assert_not_called()

    def test_reject_duplicate_v2_fields_before_verification(self):
        valid = self.contents("v2").decode()
        for field in ("platforms", "ios", "minimumSupportedBuild"):
            key = json.dumps(field)
            duplicate = valid.replace(key, f"{key}: null, {key}", 1)
            with self.subTest(field=field), patch.object(manage, "urlopen") as fetch:
                (self.root / "v2/release.json").write_text(duplicate)
                with self.assertRaisesRegex(ValueError, "Duplicate v2 field"):
                    manage.verify()
                fetch.assert_not_called()

    def test_update_requires_change_options_before_saving(self):
        for name in ("ios", "android"):
            with self.subTest(platform=name), patch.object(manage, "save") as save:
                with self.assertRaises(ValueError):
                    manage.update(name)
                save.assert_not_called()

    def test_validate_both_entries(self):
        for name in ("ios", "android"):
            data = manage.read_v2()
            del data[name]["minimumSupportedBuild"]
            with self.assertRaises(ValueError):
                manage.validate(data)
            del data[name]
            with self.assertRaises(ValueError):
                manage.validate(data)

    def test_freeze_validates_both_inputs_and_can_retry(self):
        with self.assertRaises(ValueError):
            manage.freeze("2027-01-10T12:00:00Z", "bad date")
        self.assertFalse((self.root / "ios").exists())
        self.freeze()
        shared = self.contents("ios")
        (self.root / "android/release.json").unlink()
        self.freeze()
        self.assertEqual(self.contents("ios"), shared)
        self.assertEqual(json.loads(self.contents("android"))["platforms"]["android"]["buildNumber"], 208)

    def test_verify_uses_exact_release_urls_and_detects_stale_content(self):
        self.freeze()
        staged = {
            "https://github.com/synonymdev/bitkit/releases/download/updater-v2/release.json": self.contents("v2"),
            "https://github.com/synonymdev/bitkit/releases/download/updater/release.json": self.contents("ios"),
            "https://github.com/synonymdev/bitkit-android/releases/download/updater/release.json": self.contents("android"),
        }
        with patch.object(manage, "urlopen", side_effect=lambda url, timeout: io.BytesIO(staged[url])) as fetch:
            manage.verify()
            manage.verify(legacy=True)
            self.assertEqual([call.args[0] for call in fetch.call_args_list], list(staged))
            manage.update("android", "3.3.1", 209)
            with self.assertRaises(ValueError):
                manage.verify()
            manage.verify(legacy=True)

    def test_matching_local_and_remote_legacy_files_must_have_a_valid_freeze(self):
        for field, value in (("version", "v3.2.1"), ("critical", False), ("critical", 1),
                             ("buildNumber", 214), ("url", "invalid"), ("unexpected", True)):
            self.freeze()
            shared = json.loads(self.contents("ios"))["platforms"]
            shared["ios"][field] = value
            manage.save("ios", shared)
            with self.subTest(field=field, value=value), patch.object(manage, "urlopen") as fetch:
                fetch.side_effect = [io.BytesIO(self.contents(name)) for name in ("ios", "android")]
                with self.assertRaises(ValueError):
                    manage.verify(legacy=True)
                fetch.assert_not_called()

    def test_native_android_must_match_the_shared_android_entry_and_keep_null_ios(self):
        self.freeze()
        shared = json.loads(self.contents("ios"))["platforms"]
        manage.save("android", shared)
        with self.assertRaises(ValueError):
            manage.validate_legacy()
        manage.save("android", {"ios": None, "android": dict(shared["android"], buildNumber=207)})
        with self.assertRaises(ValueError):
            manage.validate_legacy()
