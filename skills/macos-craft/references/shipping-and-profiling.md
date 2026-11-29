# Direct-Distribution Shipping & Instruments Profiling

Practical workflows for shipping native macOS apps outside the Mac App Store and diagnosing real runtime hangs/hitches via `xctrace`.

## 1. CLI Build (`xcodebuild`)

- Discover schemes/projects first: `xcodebuild -list -json`.
- Build deterministically from CLI:
  ```bash
  xcodebuild -scheme <Scheme> -configuration Debug -destination 'platform=macOS' build
  ```
- For release archives, always specify `-archivePath build/<App>.xcarchive` and inspect signing/entitlements before exporting.

## 2. Sparkle Auto-Update (Direct Distribution)

- Add `https://github.com/sparkle-project/Sparkle` via Swift Package Manager.
- **Critical timing & retention rule:** Instantiate `SPUStandardUpdaterController(startingUpdater: true, updaterDelegate: nil, userDriverDelegate: nil)` **before `applicationDidFinishLaunching` returns** AND **retain the controller itself** as a stored property (not just `controller.updater`), or automatic update checks can silently stop.
- Configure `Info.plist` with `SUFeedURL` (HTTPS URL to `appcast.xml`) and `SUPublicEDKey` (generated via Sparkle's `generate_keys` tool; keep the private EdDSA key in Keychain).
- Expose a `"Check for Updates…"` item in the App menu (`CommandGroup(after: .appInfo)`) and an automatic-check toggle in Settings.

## 3. Archive, Notarize, DMG & GitHub Release Pipeline

1. **Bump version** (`MARKETING_VERSION` + `CURRENT_PROJECT_VERSION`).
2. **Archive & Export** signed with `Developer ID Application` certificate and Hardened Runtime enabled (`--options runtime`).
3. **Notarize & Staple:**
   ```bash
   xcrun notarytool submit <App>.zip --keychain-profile "<profile>" --wait
   xcrun stapler staple <App>.app
   ```
4. **Package DMG:** Use `create-dmg` (or `hdiutil`) and staple the DMG as well (`xcrun stapler staple <App>.dmg`).
5. **Sign & Update `appcast.xml`:** Run Sparkle's `sign_update <App>.dmg` to produce the EdDSA signature and byte length, update `appcast.xml`, and publish via `gh release create v<version> <App>.dmg`.

## 4. Instruments Trace Recording & 5-Lane Analysis (`scripts/`)

Bundled pure-stdlib Python 3 tools (MIT, adapted from `AvdLee/SwiftUI-Agent-Skill`; requires Xcode's `xctrace`) convert `.trace` bundles into compact JSON/Markdown so agents can diagnose hangs and SwiftUI update storms without guessing.

- **Record a trace:**
  ```bash
  python3 <skill-dir>/scripts/record_trace.py --template "SwiftUI" --attach <AppName> --time-limit 15s --out /tmp/app.trace
  ```
- **Analyze an existing trace (Time Profiler + Hangs + Animation Hitches + SwiftUI updates + cause graph):**
  ```bash
  python3 <skill-dir>/scripts/analyze_trace.py /tmp/app.trace
  ```
- **Targeted scoping:** Use `--list-logs`, `--list-signposts`, `--window START_MS:END_MS`, or `--fanin-for <ViewName>` to isolate a specific hitch or trace a view back to its invalidation source.
- **Key triage metric — `main_running_coverage_pct`:**
  - **`< 25%`:** Main thread was **blocked** (sync I/O, lock contention, semaphore/sync wait) → move blocking work off `@MainActor`.
  - **`>= 75%`:** Main thread was **CPU-bound** (expensive body recomputation, uncached image decode, broad `@Observable` fan-out) → narrow observation or move compute off the render path.
