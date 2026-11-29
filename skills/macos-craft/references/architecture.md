# macOS Architecture, State & Verified Overrides

Decision-layer rules for native macOS apps (SwiftUI + AppKit, Swift 6, `@Observable`, SwiftPM), distilled from measured Swift 6.2 benchmarks and production macOS traps.

## 1. MV + Bounded-Context `@Observable` Stores

- **No boilerplate ViewModels:** Own domain state in `@MainActor @Observable` stores grouped by bounded context (e.g., `LibraryStore`, `WorkspaceStore`, `SettingsStore`) and inject them with `.environment(store)`. Keep `Stores/` outside `Features/` so features stay flat and composable.
- **Legitimate exception:** Sparkle's official `CheckForUpdatesViewModel` uses `ObservableObject` + `@Published` because Combine's `.assign(to: &$canCheckForUpdates)` requires it. Keep this bridge isolated.
- **Ownership rules:**
  - `@State`: ephemeral view-local UI state only (popover visibility, search text, hover).
  - `@Binding` / `@Bindable`: two-way mutation passed to a child.
  - `@Environment(Store.self)`: shared domain stores.
  - `@Entry`: stateless actions/services (`struct`) or `nil`-defaulted reference types (`Model? = nil`). Never write `@Entry var model = Model()` — the macro expands to a computed getter that allocates a new instance on every fallback read.

## 2. Verified SwiftUI Performance & Composition Overrides

- **Derive by default; don't mirror in `@State` + `.onChange`:** Use computed properties (`var visibleItems: [Item]`) as the default. Mirroring derived collections in `@State` via `.onChange(of:)` defaults to `initial: false` (rendering empty on first appearance) and creates manual-sync bugs. Only cache derived values *on the model* (updated in `didSet` or mutations) after measuring a real bottleneck.
- **Pass whole value structs freely:** Passing a dependency-free value struct (`note: Note`) to a row view only re-evaluates that single changed row, not sibling rows. Splitting into per-field parameters (`title:`, `date:`, `badge:`) hurts call sites and previews — only split when a single field mutates at high frequency.
- **Prefer key-path bindings over closure bindings:** `Binding(get:set:)` forces child re-evaluation on every parent body update (in both Debug and Release). Always prefer `$store.field` or `$model[subscript:]`.
- **Never store closures in custom `@Entry` keys:** In Debug builds, any unrelated environment write in the subtree re-evaluates readers. Wrap actions in a lightweight `struct` (e.g., `struct NavigateAction { let run: (Route) -> Void }`).
- **`equatable()` is conditional:** Only conform expensive views to `Equatable` when comparison is cheaper than recomputing the subtree and inputs are genuinely value-semantic.
- **Bottleneck triage order (highest impact first):** (1) broad observation fan-out, (2) unstable `ForEach` identity & list churn, (3) main-thread work during render, (4) image decode/resize, (5) layout/animation complexity.

## 3. Native Mac Traps

- **`UndoManager` is a system responsibility:** Wire mutations through `@Environment(\.undoManager)` (or `NSDocument.undoManager`) with contextual action names (`"Undo Rename"`, not generic `"Undo"`) instead of building a custom Memento stack.
- **TextKit 2 → TextKit 1 silent fallback:** Accessing `.layoutManager` on an `NSTextView` silently downgrades it from TextKit 2 to TextKit 1. Stay on `textLayoutManager` / `textContentStorage` unless you intentionally opt into TextKit 1 for legacy layout features.
- **Subprocesses & App Sandbox:** Direct-distributed apps can run `Process` (`Foundation.Process` / Swift `Subprocess`) freely, always capturing `terminationStatus` and avoiding blocking `@MainActor`. Sandboxed Mac App Store apps cannot execute arbitrary external binaries without explicit entitlements or XPC helper targets.
- **SwiftPM modularization:** Start with one app target + one core SwiftPM library target. Don't prematurely split into 10 micro-packages — each module boundary adds compile-time and public-API friction.
