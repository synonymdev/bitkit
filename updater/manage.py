"""Prepare Bitkit updater files locally and verify the published release assets."""

import argparse
import json
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parent
VERSION = "3.3.0"
RELEASES = "https://github.com/synonymdev/{}/releases"
V2_URL = RELEASES.format("bitkit") + "/download/updater-v2/release.json"
LEGACY_URLS = {
    "ios": RELEASES.format("bitkit") + "/download/updater/release.json",
    "android": RELEASES.format("bitkit-android") + "/download/updater/release.json",
}
STORES = {
    "ios": "https://apps.apple.com/app/bitkit-wallet/id6502440655",
    "android": "https://play.google.com/store/apps/details?id=to.bitkit",
}


def save(feed, platforms):
    path = ROOT / feed / "release.json"
    path.parent.mkdir(exist_ok=True)
    data = json.dumps({"platforms": platforms}, indent=2) + "\n"
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as temp:
        temp.write(data)
    Path(temp.name).replace(path)


def validate(platforms):
    if not isinstance(platforms, dict) or platforms.keys() != STORES.keys():
        raise ValueError("Both ios and android are required")
    for name, entry in platforms.items():
        if not isinstance(entry, dict) or entry.keys() != {"version", "buildNumber", "minimumSupportedBuild"}:
            raise ValueError(f"Unexpected v2 fields for {name}")
        version = entry["version"]
        latest = entry["buildNumber"]
        minimum = entry["minimumSupportedBuild"]
        if not isinstance(version, str) or not version.strip():
            raise ValueError(f"Missing {name} version")
        if type(minimum) is not int or type(latest) is not int or not 1 <= minimum <= latest <= 2147483647:
            raise ValueError(f"Invalid {name} minimum or latest build")


def unique_v2_fields(pairs):
    # Native decoders may disagree on which value to use for a repeated key.
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate v2 field")
    return fields


def read_v2():
    data = json.loads((ROOT / "v2/release.json").read_text(), object_pairs_hook=unique_v2_fields)
    if not isinstance(data, dict) or data.keys() != {"platforms"}:
        raise ValueError("Expected only platforms at the v2 root")
    validate(data["platforms"])
    return data["platforms"]


def initialize(ios, android):
    platforms = {
        name: {"version": VERSION, "buildNumber": build, "minimumSupportedBuild": build}
        for name, build in (("ios", ios), ("android", android))
    }
    validate(platforms)
    if (ROOT / "v2/release.json").exists() and read_v2() != platforms:
        raise ValueError("Already initialized. Use update for later releases")
    save("v2", platforms)


def update(platform, version=None, build=None, minimum=None):
    if (version is None) != (build is None):
        raise ValueError("Supply both version and build for a release")
    if build is None and minimum is None:
        raise ValueError("Supply --version and --build or --minimum")
    platforms = read_v2()
    entry = platforms[platform]
    if build is not None:
        if build < entry["buildNumber"]:
            raise ValueError("Latest build cannot decrease")
        entry.update(version=version, buildNumber=build)
    if minimum is not None:
        entry["minimumSupportedBuild"] = minimum
    validate(platforms)
    save("v2", platforms)


def legacy_entry(name, build, date):
    datetime.strptime(date, "%Y-%m-%dT%H:%M:%SZ")
    return {
        "version": "v" + VERSION,
        "buildNumber": build,
        "notes": RELEASES.format("bitkit-" + name) + "/tag/v" + VERSION,
        "pub_date": date,
        "url": STORES[name],
        "critical": True,
    }


def freeze(ios_date, android_date):
    platforms = read_v2()
    legacy = {}
    for name, date in (("ios", ios_date), ("android", android_date)):
        policy = platforms[name]
        build = policy["buildNumber"]
        if policy["version"] != VERSION or policy["minimumSupportedBuild"] != build:
            raise ValueError("Freeze requires the initial 3.3.0 policies")
        legacy[name] = legacy_entry(name, build, date)
    # Both files can be regenerated from the initial v2 policy after an interrupted freeze.
    save("ios", legacy)
    save("android", {"ios": None, "android": legacy["android"]})


def validate_legacy():
    policies = read_v2()
    shared = json.loads((ROOT / "ios/release.json").read_text())
    native = json.loads((ROOT / "android/release.json").read_text())
    expected = {}
    for name, policy in policies.items():
        entry = shared["platforms"][name]
        build = entry["buildNumber"]
        if type(build) is not int or not 1 <= build <= policy["buildNumber"]:
            raise ValueError(f"Invalid legacy {name} build")
        if policy["version"] == VERSION and build != policy["buildNumber"]:
            raise ValueError(f"Wrong legacy {name} cutoff")
        expected[name] = legacy_entry(name, build, entry["pub_date"])
    # Compare JSON types too. Python considers True and 1 equal.
    expected_native = {"ios": None, "android": expected["android"]}
    actual = json.dumps([shared, native], sort_keys=True)
    required = json.dumps([{"platforms": expected}, {"platforms": expected_native}], sort_keys=True)
    if actual != required:
        raise ValueError("Both legacy files must match the mandatory 3.3.0 schema")


def verify(legacy=False):
    if legacy:
        validate_legacy()
    else:
        read_v2()
    feeds = LEGACY_URLS if legacy else {"v2": V2_URL}
    for name, url in feeds.items():
        expected = (ROOT / name / "release.json").read_bytes()
        with urlopen(url, timeout=30) as response:
            if response.read() != expected:
                raise ValueError(f"Published file differs from {name}/release.json at {url}")
        print(f"Verified {url}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--ios", type=int, required=True)
    init.add_argument("--android", type=int, required=True)
    patch = commands.add_parser("update")
    patch.add_argument("platform", choices=STORES)
    patch.add_argument("--version")
    patch.add_argument("--build", type=int)
    patch.add_argument("--minimum", type=int)
    cutover = commands.add_parser("freeze")
    cutover.add_argument("--ios-date", required=True)
    cutover.add_argument("--android-date", required=True)
    for command in ("validate", "verify"):
        commands.add_parser(command).add_argument("--legacy", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "init":
            initialize(args.ios, args.android)
        elif args.command == "update":
            update(args.platform, args.version, args.build, args.minimum)
        elif args.command == "freeze":
            freeze(args.ios_date, args.android_date)
        elif args.command == "verify":
            verify(args.legacy)
        elif args.command == "validate" and args.legacy:
            validate_legacy()
        else:
            read_v2()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
