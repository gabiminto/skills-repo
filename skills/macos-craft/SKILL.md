---
name: macos-craft
description: Design, build, review, profile, and ship native macOS apps with SwiftUI and AppKit that follow genuine Mac conventions (menus, shortcuts, windows, drag-and-drop, pasteboard, state restoration, accessibility) with MV + @Observable architecture, restrained Liquid Glass chrome, direct-distribution shipping (Sparkle/DMG/notarization), and xctrace Instruments profiling. Use whenever building, refactoring, debugging, profiling, or shipping a native macOS app, menu-bar utility, document editor, or Settings window.
---

# macOS Craft

Build macOS apps that feel unmistakably native — where **behaviour beats appearance**, **SwiftUI is the default with surgical AppKit bridges**, **Liquid Glass is used with restraint on system chrome while content surfaces stay solid and crisp**, and every architectural decision is grounded in measured Swift 6 / macOS behaviour.

Works alongside `write-swift` (Swift language idioms). Keep `SKILL.md` focused on workflow and load deep guides from `references/` on demand.

## Core Principles

1. **Behaviour beats appearance:** Prefer real native controls. Whenever a long-time Mac user wonders *"I hope this works"* (drag to Finder, `Cmd+Z`, `Space` for Quick Look, `Cmd+Click` multi-select, right-click context menu, `Cmd+,` for Settings), make it work.
2. **Restrained Liquid Glass & crisp content:** Use macOS 26 Tahoe Liquid Glass tastefully on window chrome, toolbars, floating controls, or Settings sidebars — never glass-on-glass and never translucent content cards. Always provide solid fallbacks for macOS 14–15 and `@Environment(\.accessibilityReduceTransparency)`.
3. **SwiftUI-first, AppKit without hesitation for system surfaces:** Default to SwiftUI (`WindowGroup`, `DocumentGroup`, `NavigationSplitView`, `Table`, `Settings`). Drop to AppKit surgically for verified SwiftUI gaps (focus rings, emphasized selection, source-side drag feedback, precise toolbars) and macOS system surfaces (`NSPanel`, `NSStatusItem` + `NSPopover`, Dock activation policy, Carbon global hotkeys, `NSAlert` suppression).
4. **MV + `@Observable` architecture:** Put domain state in bounded-context `@Observable` stores injected via `.environment(store)`. Derive computed properties by default instead of mirroring state in `@State` + `.onChange`. Treat `UndoManager` as a system responsibility.

## End-to-End Workflow

### 1. Classify the Mac Shape
Before laying out screens, identify the app's shape: **document-based** (`NSDocument` / `DocumentGroup`), **shoebox/library** (sidebar + list + detail), **utility / menu-bar** (`MenuBarExtra` or `NSStatusItem`), **workspace** (multi-pane + inspectors), or **hybrid**. List the core objects that can be selected, dragged, copied, undone, and persisted.

### 2. Design the Command Model First
Menus and shortcuts come before screen polish:
- Include standard **App, File, Edit, View, Window, Help** menus (omit File only if non-document).
- Every primary action reachable by mouse must exist in the menu bar or a contextual menu with a standard shortcut (`Cmd+N/O/W/S/Z/F/,`, `Esc` to cancel, `Return` for default action, `Delete` to remove, `Space` for Quick Look).
- Update menu titles and enabled states dynamically; never ship a hamburger menu or iOS bottom tab bar.

### 3. Map Native Affordances & Substrate
For each major view, define selection model, keyboard traversal (`Tab`, arrows, `Cmd+Click`, `Shift+Click`), multi-UTType copy/paste, drag-and-drop (in, out, and to/from Finder), context menu, and persisted state. Check `references/appkit-patterns.md` before building menu-bar popovers, floating panels, global hotkeys, or custom Tahoe Settings windows.

### 4. Structure State & Views Cleanly
Follow `references/architecture.md`:
- Use `@Observable` stores via `.environment(store)`; avoid boilerplate ViewModels (sole documented exception: Sparkle's `ObservableObject` bridge).
- Derive collections with computed properties first; only cache on the model after measuring a real bottleneck.
- Pass whole dependency-free value structs to child views unless a field mutates at high frequency; prefer key-path bindings (`$model.flag`) over closure bindings (`Binding(get:set:)`).
- Keep `@Entry` defaults for reference types `nil` (avoid creating fresh instances on fallback reads).

### 5. Build Windows, Toolbars, & Restrained Chrome
- Keep windows freely resizable with sensible minimums, native traffic lights untouched, and state persisted (`WindowGroup` / `setFrameAutosaveName`).
- Use unified titlebar + customizable toolbars (`.windowToolbarStyle(.unified)`, `.searchable(placement: .toolbar)`).
- Use compact Mac pointer controls (`22–28pt`, not iOS `44pt`), SF Pro / SF Mono defaults (intentional overrides allowed when purposeful), and semantic colors for Light/Dark modes.
- Apply Liquid Glass sparingly to chrome/toolbars/floating controls; keep reading, editing, and data surfaces solid and high-contrast.

### 6. Persist Meaningful State & Progressive Disclosure
Remember window size/position, sidebar/split widths, column visibility, sort order, disclosure states, and preferences (never transient alert positions). Start with calm defaults and reveal power via inspectors, Option-key alternates, contextual menus, and customizable toolbars.

### 7. Verify, Profile, & Ship
- **Native QA & Accessibility:** Run the checklist in `references/hig-and-qa.md` (VoiceOver labels, Full Keyboard Access, `Reduce Motion`, `Reduce Transparency`, `Bold Text`, `Increase Contrast`, multi-display, relaunch restoration, and *"I wonder if this works"* tests).
- **Performance Profiling:** When diagnosing hangs, hitches, or SwiftUI update storms, use the bundled stdlib Python `xctrace` scripts (`scripts/record_trace.py` and `scripts/analyze_trace.py`) documented in `references/shipping-and-profiling.md`.
- **Direct Distribution:** For shipping outside the Mac App Store (Sparkle auto-update, `create-dmg`, notarization, EdDSA `appcast.xml`), follow `references/shipping-and-profiling.md`.

## On-Demand References

| When working on... | Load |
| :--- | :--- |
| State ownership, MV stores, SwiftUI overrides, `UndoManager`, TextKit 2→1, subprocesses | `references/architecture.md` |
| SwiftUI-vs-AppKit gap map, `NSPanel`, `NSStatusItem`, Dock policy, screen Y-axis flip, hotkeys, Tahoe Settings | `references/appkit-patterns.md` |
| macOS HIG rules, Liquid Glass restraint, accessibility env keys, *"I wonder if this works"* QA rubric | `references/hig-and-qa.md` |
| Sparkle auto-update, notarized DMG release pipeline, `xctrace` Instruments recording & 5-lane analysis | `references/shipping-and-profiling.md` |
