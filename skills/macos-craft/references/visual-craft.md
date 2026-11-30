# Visual Craft, Aesthetic Direction & Motion

How to make a native macOS app look like it was crafted by a small studio (Craft, Things, Linear, Bear, Raycast) rather than a default gray utility or an AI-generated template. Native controls carry navigation and behaviour; **taste lives in surface temperature, typography, spacing rhythm, restraint, spring motion, and one signature detail**.

## 1. Pick a Design Direction First (Never Start From a Blank Utility)

Before writing SwiftUI views, pick one intentional school rooted in the product's subject (and offer 2–3 distinct directions when the brief is open-ended):

| School | Visual Signature | Best For | Reference Feel |
| :--- | :--- | :--- | :--- |
| **Warm Minimal** | Soft tonal neutrals, subtle paper/ink warmth, generous breathing room, calm contrast | Notes, writing, personal productivity, reading | Craft, Bear, Notion |
| **Functional Precision** | Crisp compact density, refined hairline separators, monospace data accents, tactile controls | Task managers, dev utilities, file tools | Things, OmniFocus, Nova |
| **Expressive Studio** | Confident single accent, high-craft dark/light tonal layering, purposeful spring choreography | Creative tools, issue trackers, command palettes | Linear, Raycast, Sketch |
| **Editorial** | Display serif or expressive headline type paired with quiet SF Pro chrome, open margins | Readers, publishing, research, journals | Apple News, iA Writer |
| **Informational** | High-clarity tabular data (`tabular-nums`), muted chrome, color reserved strictly for signal | Monitors, analytics, financial & audio tools | Instruments, Logic, Bloomberg |

## 2. Compact Token System (Define Before Touching Layout)

Plan a tight visual token set before writing layout code:

- **Color (4–6 named roles, Light + Dark):** `canvas`, `surface` (solid, opaque), `primaryText`, `secondaryText`, `accent` (one signature accent), and `signal` (semantic status). Mind **surface temperature**: warm blacks (`#141312`) ≠ cool slate blacks (`#111317`) ≠ pure `#000000`. Verify contrast (`>= 4.5:1` for body text, `>= 3:1` for large/bold text and UI strokes).
- **Typography:** Keep SF Pro for menus, toolbars, and controls so the app stays unmistakably Mac. Spend personality in **display titles, hero headers, empty states, and content areas** (e.g., New York serif, SF Rounded, or a deliberate bundled display face) and use SF Mono with `.monospacedDigit()` for metrics, timestamps, and shortcuts.
- **Restrained Liquid Glass:** Reserve macOS 26 Tahoe Liquid Glass for **floating chrome, toolbars, popovers, and sidebar depth** — never stack glass-on-glass and never make primary reading, editing, or data cards translucent. Always provide crisp solid fallbacks for macOS 14–15 and `accessibilityReduceTransparency`.
- **One Signature Detail:** Name the single memorable craft detail that belongs specifically to this app (e.g., a tactile status pill, an animated completion check, a custom canvas header, a signature inspector reveal) — and keep everything around it quiet.

## 3. Anti-AI-Slop Rules

Reject these generic tells immediately:
- **No purple-blue SaaS gradients**, neon glow cards, rainbow status pills, or rounded cards with thick colored left stripes.
- **No emoji as UI icons.** Use SF Symbols matching adjacent text weight and scale for standard Mac chrome; use the `draw-icons` skill for custom product glyphs, brand marks, and layered macOS app icons so stroke weights and geometry feel native.
- **No template filler:** Don't slap `01 / 02 / 03` markers on non-sequential items, giant KPI numbers over tiny uppercase labels on every screen, or walls of identical bordered cards when a clean native list, table, or grouped inset form reads better.
- **Remove one accessory:** Before finishing a view, ask what single divider, badge, border, or label can be removed without losing clarity.

## 4. Spring-Physics Motion & Micro-Interactions

Motion should feel physical, brief, and cancellable — never decorative fluff:
- **Springs over rigid easing:** Prefer SwiftUI springs (`.spring(duration: 0.25, bounce: 0.15)` for crisp UI snaps; `.snappy` / `.smooth` presets) so interrupted gestures retarget naturally without snapping.
- **Timing budgets:** Hover/press feedback and taps `<= 150–250ms`; panel/inspector reveals and layout transitions `250–400ms`; confirmation states `700–900ms`. Keep frequent everyday actions (switching list rows, typing, toggling checkboxes) nearly instant.
- **One orchestrated moment:** Invest in one meaningful transition per screen (e.g., `matchedGeometryEffect` selection indicator, smooth inspector slide, or symbol `.symbolEffect(.bounce)` on completion) rather than animating everything at once.
- **Respect `accessibilityReduceMotion`:** Replace spatial slides/springs with subtle opacity crossfades (or instant updates) when Reduce Motion is on.

## 5. Five-Dimension Visual Craft Review (Gate >= 7/10 Each)

Before shipping a screen or polish pass, score it honestly out of 10 on each dimension and fix anything below 7:
1. **Philosophy Consistency:** Does every surface, font, and control match the chosen design school?
2. **Visual Hierarchy:** Does your eye land on the primary content first, with quiet chrome receding behind it?
3. **Detail Execution:** Are alignment, optical margins, icon weights, Light/Dark contrast, and hover/focus states exact?
4. **Native Fit:** Do menus, shortcuts, selection, and window behaviour still feel 100% Mac?
5. **Originality / Signature:** Is there at least one intentional, memorable craft detail that keeps it from looking like a stock utility?
