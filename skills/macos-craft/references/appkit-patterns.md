# AppKit Bridge & Native macOS System Patterns

Use SwiftUI by default, and bridge to AppKit cleanly wherever macOS system behaviour or verified SwiftUI gaps require it.

## 1. Verified SwiftUI → AppKit Gap Map

Bridge just the affected control (`NSViewRepresentable` / `NSWindowController`) rather than rewriting the whole app in AppKit when you need:
- **Context-menu focus rings & emphasized list selection** (`NSTableView` / `NSOutlineView` first-responder highlight vs inactive highlight).
- **Source-side drag feedback** (custom drag images, multi-item spring-loading, Finder promised files via `NSFilePromiseProvider`).
- **Type-while-arrow search** (keeping focus in a search field while Up/Down arrows move selection in a results list).
- **Precisely arranged toolbars** (`NSToolbar` with custom flexible spaces, tracking separators, and user-customizable item identifiers).
- **Document proxy icons & titlebar editing** (`window.representedURL`, `window.isDocumentEdited`).

## 2. Windows, Panels & Restrained Tahoe Settings

- **`NSPanel` vs `NSWindow`:** Use `NSPanel` with `.nonactivatingPanel` (plus `.floating` or `.statusBar` window level and `collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]`) for floating utilities, command palettes, or notch overlays that must appear over fullscreen apps without stealing focus from the user's active workspace.
- **Settings Window:**
  - *Standard SwiftUI:* `Settings { SettingsView() }` automatically wires `Cmd+,` and fits simple preference panes.
  - *macOS 26 Tahoe Liquid Glass Settings:* SwiftUI's `Settings` / `Window` scene doesn't expose `.fullSizeContentView` for Tahoe's rounded sidebar-glass chrome. When you want a full multi-pane Tahoe Settings window, host a `NavigationSplitView` inside an `NSWindowController` with `.fullSizeContentView`, `titlebarAppearsTransparent = true`, `toolbarStyle = .unified`, and a solid fallback when `@Environment(\.accessibilityReduceTransparency)` is true or on macOS 14–15.
- **Traffic lights:** Never hide or reposition close/minimize/zoom buttons; preserve their native top-left hit targets even with transparent titlebars.

## 3. Menu Bar Apps & Dock Policy

- **`MenuBarExtra` vs `NSStatusItem` + `NSPopover`:** Use SwiftUI `MenuBarExtra` (`.window` or `.menu` style) for straightforward utilities. Drop to `NSStatusItem` + `NSPopover` when you need right-click vs left-click differentiation, custom detached/resizable popovers, or exact click-outside dismissal control.
- **Dock icon toggling (activation policy):** Switch between `NSApp.setActivationPolicy(.accessory)` (menu-bar only) and `.regular` (Dock icon + menu bar when a main window or Settings opens). Always call `NSApp.activate(ignoringOtherApps: true)` when bringing a window forward from an `.accessory` app.

## 4. Screen Geometry, Shortcuts & System Integration

- **Multi-monitor & Y-axis flip:** AppKit `NSScreen` coordinates have `(0, 0)` at the **bottom-left** of the primary display (`NSScreen.screens[0]`), whereas CoreGraphics / SwiftUI use **top-left**. Always compute positions against `screen.visibleFrame` (excludes menu bar and Dock), not `screen.frame`.
- **3-tier keyboard shortcuts:**
  1. *In-app commands:* SwiftUI `.keyboardShortcut(...)` inside `.commands { }` (surfaces automatically in the menu bar).
  2. *Window-local raw events:* `NSEvent.addLocalMonitorForEvents(matching: .keyDown)` for type-while-arrow or custom key chords.
  3. *System-wide global hotkeys:* Carbon `RegisterEventHotKey` (or `KeyboardShortcuts` SPM package) — works without requiring Accessibility permission, unlike global `NSEvent` monitors.
- **Recurring `NSAlert` suppression:** For repeat confirmations, set `alert.showsSuppressionButton = true`, title it `"Do not ask again"`, and persist the flag in `UserDefaults`. Never show modal alerts for routine success — use inline status or subtle toolbar feedback.
- **Native system hooks:** `QLPreviewPanel` / `.quickLookPreview()` for `Space` previews, `NSWorkspace.shared` for Finder reveal (`activateFileViewerSelecting`), `NSPasteboard` with multiple public `UTType` representations, and `AppIntents` for Shortcuts integration.
