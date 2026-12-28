---
description: Prepare, publish and verify Bitkit's shared v2 updater and the one-time 3.3.0 legacy freeze.
---

# Bitkit updater

Run from the root of `synonymdev/bitkit`. Both native apps from 3.3.0 onward read one [v2 asset](https://github.com/synonymdev/bitkit/releases/download/updater-v2/release.json) from this repository. The source is `updater/v2/release.json`, generated at initialization using confirmed build numbers. Each platform has its own version, latest build and minimum supported build. An installed build below the minimum requires an update. At the minimum and below latest, the prompt is optional. At or above latest, there is no prompt.

Serialize releases across platforms. Start from the latest merged manifest, verify it matches the published asset, and coordinate with anyone publishing the other platform. If the published copy differs, reconcile before editing. For every change, show the version, build and minimum for **both** platforms, confirm the diff and obtain release approval before publishing. Record the reviewed JSON files in a signed commit. After upload, check the exact bytes at the client URL and report the links and result.

## One-time 3.3.0 rollout

1. Confirm the final 3.3.0 store candidate build numbers from the signed app tags and store records. Use iOS `CFBundleVersion` and Android `versionCode`. Set `IOS_BUILD` and `ANDROID_BUILD` accordingly. Before releasing either app, generate v2. Each platform starts with its minimum equal to its own 3.3.0 build. Review and merge the file, then create the dedicated prerelease from that merged commit.

```sh
python3 updater/manage.py init --ios "$IOS_BUILD" --android "$ANDROID_BUILD"
python3 updater/manage.py validate
python3 -B -m unittest discover -s updater -v
```

```sh
gh release create updater-v2 updater/v2/release.json --repo synonymdev/bitkit --target "$MERGED_SHA" --prerelease --title "Updater v2" --notes "Shared Bitkit iOS and Android update policy"
python3 updater/manage.py verify
```

2. Once **both** 3.3.0 builds are available to all users in their stores, freeze the two legacy assets before publishing any optional patch. For each native repository, resolve the `v3.3.0` tag via `gh api repos/synonymdev/REPO/git/ref/tags/v3.3.0`. Use the annotated tag object's `tagger.date` or the lightweight tag commit's `committer.date` in UTC (`YYYY-MM-DDTHH:MM:SSZ`) for `IOS_DATE` and `ANDROID_DATE`. Verify v2 before generating the files.

```sh
python3 updater/manage.py verify
python3 updater/manage.py freeze --ios-date "$IOS_DATE" --android-date "$ANDROID_DATE"
python3 updater/manage.py validate --legacy
```

3. Review both legacy files. All populated entries must have `critical: true`, the respective 3.3.0 builds and store URLs. [Legacy iOS and React Native 1.1.6](https://github.com/synonymdev/bitkit/releases/download/updater/release.json) require both entries. [Legacy native Android](https://github.com/synonymdev/bitkit-android/releases/download/updater/release.json) requires `ios: null` and strict legacy fields. Record and merge both files, then upload from the approved revision.

```sh
gh release upload updater updater/ios/release.json --clobber --repo synonymdev/bitkit
gh release upload updater updater/android/release.json --clobber --repo synonymdev/bitkit-android
python3 updater/manage.py verify --legacy
```

If an upload fails, compare each asset with its approved file, retry only the missing or mismatched upload and verify both again. Keep both legacy assets frozen at 3.3.0. A 3.2.1 user skipping that release will still be sent to the store for the latest version.

## Subsequent releases and rollback

1. Verify the starting revision with `python3 updater/manage.py verify`. Confirm the selected platform (`ios` or `android`) and its available store build. Set `PLATFORM`, `VERSION` (for example `3.3.1`) and `BUILD`. A normal patch preserves both minima and the other platform's entire entry.

```sh
python3 updater/manage.py update "$PLATFORM" --version "$VERSION" --build "$BUILD"
```

2. To require a newer build, confirm its availability to all affected store users before setting `MINIMUM`. To roll back a minimum, use its previous supported value from the last known good revision, keeping the latest available build. The same command works independently of a patch.

```sh
python3 updater/manage.py update "$PLATFORM" --minimum "$MINIMUM"
```

3. Validate, review and merge the policy. From the approved revision publish only v2. Check the starting revision is still current on the release before replacing the asset. If interrupted, retry the same approved file and verify again.

```sh
python3 updater/manage.py validate
gh release upload updater-v2 updater/v2/release.json --clobber --repo synonymdev/bitkit
python3 updater/manage.py verify
python3 updater/manage.py verify --legacy
```
