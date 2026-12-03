---
name: frontend-craft
description: Design, build, critique, and polish production-grade web interfaces pairing a minimal two-tone dithered editorial aesthetic (subtle organic corner Bayer blobs, gradient-masked button dithering, 100% solid opaque tonal surfaces, clean solid meters, curated open-source display + pixel/mono typography, subtle grain) with modern UI component systems (dithercn, draw-icons, shadcn/ui, ui-design-brain, web-design-guidelines, fix-layout-shift, Tailwind CSS, Radix UI, Tabler Icons, Sonner, Vaul, cmdk, Recharts/Tremor, Magic UI, Mantine, daisyUI, Storybook). Use whenever the user asks to build, redesign, style, audit, or polish a website, landing page, web app, dashboard, UI component, or design system.
---

# Frontend Craft

Build distinctive, calm, production-grade web interfaces that fuse a **minimal two-tone dithered editorial aesthetic** with **modern, un-cluttered UI component craft** — coordinating companion skills `dithercn`, `draw-icons`, `shadcn`, `ui-design-brain`, `web-design-guidelines`, and `fix-layout-shift` without falling into boxy bordered rectangles, translucent glassmorphism, layout shifts, or generic AI templates.

## Companion Skills (Use Together)

- **`dithercn`** (`opencoredev/dithercn`): Dither engine and technique guide (`--dither-ink`, `--dither-paper`, `--dither-cell`) for subtle organic corner Bayer fields, CSS mask-composited directional button/edge dithers, and theme-synced light/dark dithering.
- **`draw-icons`** (`ronykax/skills`): Design, lint, render, and build custom SVG icon sets (`icons.yaml` DNA, shared parts, pixel/duotone/outline/filled styles, visual consistency sheets) whenever a product needs custom icons or a cohesive bespoke icon set instead of stock icons.
- **`shadcn`** (`shadcn-ui/ui`): Use for React/Next.js/Vite projects with `components.json` — inspect via `npx shadcn@latest info --json`, compose real primitives (`FieldGroup`/`Field`, `ToggleGroup`, `Tabs`, `Sheet`/`Drawer`, `Dialog`, `Alert`, `Empty`, `Skeleton`, `Separator`, `Command`, `Chart`), use `gap-*` and `size-*`, and never hand-roll styled `div`s when a component exists.
- **`ui-design-brain`** (`carmahhawwari/ui-design-brain`): Use for component ergonomics across 60+ UI patterns (8px spacing grid, verb-first buttons with one primary CTA per section, sticky table headers with right-aligned numbers, skeleton loaders over spinners, no rainbow badges, shadow OR subtle tonal surface — never heavy borders everywhere).
- **`web-design-guidelines`** (`vercel-labs/agent-skills`): Use as the final `file:line` review pass to audit spacing, contrast, focus management, motion, and accessibility.
- **`fix-layout-shift`** (`emilkowalski/skills`): Audit and eliminate Cumulative Layout Shift (CLS) on cold-cache throttled loads and interactive flows at desktop and mobile widths — fixing root causes via reserved space, explicit media dimensions/`aspect-ratio`, metric-matched font fallbacks (`size-adjust`), `tabular-nums`, and content-sized skeletons.

All companion skills MUST remain subordinate to the visual direction and typography rules below so every interface keeps the minimal two-tone dithered character.

## Step 1: Pick the Surface Mode

Choose one mode based on the surface being built (not the company). The mode decides whether expression or scanability wins when they conflict:

- **Persuade** (landing pages, marketing, portfolios): Commit to one commanding ordered-Bayer dithered or halftone centerpiece, bold editorial typography, and generous negative space. Spend boldness in one place and keep surrounding elements quiet.
- **Operate** (dashboards, admin tools, forms, SaaS apps): Prioritize calm scanability, solid opaque tonal surface hierarchy, keyboard navigation, and modern component ergonomics while preserving the same two-tone palette, bundled typography, and whisper-subtle corner-only dither accents rather than noisy chrome or oversized decorative banners.
- **Read** (docs, blogs, articles, changelogs): Optimize for reading measure (60-72ch), typographic hierarchy, calm contrast, and clean code/table formatting.
- **Experience** (interactive showcases, creative tools): Prioritize tactile interaction feedback, purposeful procedural visuals (Bayer dithering, halftone fields, live telemetry), and spatial craft.

## Step 2: Apply the Aesthetic Direction (Minimal Two-Tone Dithered + Modern Component Restraint)

Unless the user asks for a different brand look, design around this signature direction:

1. **Minimal two-tone matte palette (100% solid opaque surfaces, any hue):** Pick one deep matte ground (or warm paper ground), one solid elevated tonal surface (`--surface`), one solid inset surface (`--surface-sub`), one crisp contrasting ink, and at most one restrained accent. **Never use translucent cards, semi-transparent headers, or `backdrop-filter` glassmorphism** — surfaces must stay 100% opaque so background textures never bleed through content. Examples: volcanic ash `#101214` + `#171A1E` + `#20242A` + bone `#ECE7DC` + amber `#E86A2C`; warm paper `#F2EDE4` + `#FAF7F0` + `#EBE5D9` + ink `#16181A` + vermilion `#C93B1D`; forest `#243B2E` + bone `#EAE5D9` + chartreuse `#D7F25A`; blueprint `#0E1826` + ice `#EAEEF5` + sky `#56C2FF`.
2. **Tonal hierarchy over rectangle-border clutter:** Separate regions with **generous whitespace (`8px` grid) and solid tonal surface shifts** — NOT sharp colored borders around every panel, badge, or eyebrow. Never wrap every section in a heavy `1px` rectangle, never stack boxed `[×]` registration tags on every heading, and never put both a heavy border and a drop shadow on the same surface. Use soft radii (`10px–16px`) on elevated surfaces and whisper-quiet dividers (`opacity 0.08`) only between repeated list/table rows.
3. **Restrained, organic ordered dithering (`dithercn`):** Bind every dither to theme tokens (`--dither-ink`, `--dither-paper`) and keep it whisper-subtle and clear of main content:
   - **Ambient corner backgrounds (organic corner-anchored blobs, never squares, radial circles, or pale corner gaps):** Confine background Bayer dithering strictly to compact, gently drifting 3-lobe Gaussian metaball blobs anchored **directly on the literal outer corner vertex `(w, h)`** (tiny drift `±0.02`) with the two secondary lobes feathering along the bottom and side edges — never pulled inward (e.g. `0.78w, 0.80h`), which leaves an empty pale pocket in the corner. Use fine `2px` cells, a soft low-contrast ink blend (`~0.14–0.15`), a non-zero Bayer threshold offset (`+ 0.03125` so `BAYER4[0][0] === 0` never lights up a rectangular grid), and a field cutoff floor (`Math.max(0, field - 0.18)`) inside a generous bounding box so the blob drops to literal `0` with zero square or circular clipping. Throttle subtle motion (~15fps) and hold still on `prefers-reduced-motion`. Skip oversized decorative wavy banners unless explicitly requested.
   - **Meters, progress bars, & gauges (clean solid fills, NO bar dithers):** Use crisp, thin (`6px`) rounded solid semantic bars rather than dithered or striped bar fills. Pair labels with monochrome `currentColor` agent/brand SVG marks where helpful, order longer-window ceilings above shorter windows, and dim/gray out dependent windows when their parent ceiling is exhausted.
   - **Primary buttons (directional edge-fade mask, never uniform overlay):** Keep primary buttons solid and labels razor-sharp (never coat the whole button face in muddy gray dots or fade the whole button on hover). Apply fine halftone dots strictly along one edge (e.g., bottom-edge fade in `var(--bg)`) using CSS `mask-composite` (`source-in` / `intersect`) that brightens subtly on hover while keeping button opacity `1`.
   - **Headings & key metrics:** Keep text as real selectable HTML on solid surfaces rather than baking text into canvases.
4. **Curated open-source typography system (strict role separation):** Use the curated SIL OFL font stack bundled in `fonts/` (auto-installed on macOS and Linux by `./install.sh` via `scripts/sync-fonts.py`) rather than generic display defaults like Instrument Serif or JetBrains Mono:
   - **Primary display & hero faces:**
     - **Funnel Display** (`fonts/funnel-display/`): **default primary face for general headers and heroes**, set with tight negative tracking (`letter-spacing: -0.07em`, acceptable range `-0.08em` to `-0.06em`).
     - **Redaction** (all 7 grades bundled in `fonts/redaction/`: `0`, `10`, `20`, `35`, `50`, `70`, `100`): secondary editorial/display face, favoring `Redaction 35`–`50` for expressive texture while keeping text legible. **Legibility ceiling:** grades above `50` (`70`, `100`) are mostly illegible — refrain from exceeding `50` unless intentional unreadability is genuinely necessary for the state. **Diegetic Grade-Shift Constraint:** Whenever Redaction is used, its degradation grade must be dynamically coupled to the content so it can shift by at least one grade step in **both directions** (clearer and more degraded) in response to a meaningful rise or fall in underlying state, integrity, fidelity, or progress. Never expose a direct control whose sole purpose is toggling or scrubbing the font grade; the shift must emerge naturally from a content-relevant change so the visual degradation or sharpening carries semantic meaning.
     - **Bagnard** (`fonts/bagnard/`, `@fontsource/bagnard`): raw carved display serif alternative.
   - **Technical, pixel, and schematic monospace:**
     - **Departure Mono** (`fonts/departure-mono/`): lo-fi pixel monospace at `11px` increments for quiet status metadata and telemetry.
     - **Geist Pixel** (`fonts/geist-pixel/`): pixel-grid micro-accents and status indicators.
     - **Geist Mono** (`fonts/geist-mono/`): crisp technical monospace for tabular numerals, specs, timestamps, and code.
   - **Optional / sparing accent faces (strict constraints):**
     - **Borges** (`fonts/borges/`, `letter-spacing: -0.08em` locked so glyphs stay connected): **optional** — never required, never inline with or behind readable text; use only as isolated page-margin or background decoration well clear of copy.
     - **Ribes** (`fonts/ribes/`, SIL OFL): use **sparingly** (short expressive accents/tags) — **never** as default readable body text.
   - **Normal body copy & subtext:** **Inter** (`fonts/inter/`) or **Poppins** (`fonts/poppins/`), or **Buenard** (`fonts/buenard/`, SIL OFL) when a readable serif body face is required.

## Step 3: Write a Short Design Plan Before Coding

For any new page or major redesign, write a compact plan first (or record it in `DESIGN.md` / `PRODUCT.md` if the repo uses them):

1. **Subject, audience, and primary job:** One sentence on who uses this and what they must accomplish.
2. **Tokens:** Ground, solid elevated surface, solid inset surface, ink, muted ink, subtle seam, and single accent in CSS custom properties, plus display, mono, and body font roles.
3. **Focal point & dither role:** Name where restrained corner blobs or directional button edge-fades appear and confirm all main surfaces stay 100% solid opaque and clear of noise.
4. **Component stack:** Pick the default stack below unless an escape hatch clearly fits better.

## Step 4: Apply the Opinionated Component Stack

Use one clean default stack rather than mixing competing libraries (see `references/stack-guide.md` for concrete component recipes across all 15 repos):

- **Styling foundation:** **Tailwind CSS** with semantic CSS variables (`--bg`, `--surface`, `--surface-sub`, `--ink`, `--muted`, `--accent`). Escape hatch: **daisyUI** for lightweight non-React / plain-HTML Tailwind apps.
- **Core UI primitives:** **shadcn/ui** on top of **Radix UI Primitives** (or Base UI per `components.json`) for accessible dialogs, sheets, popovers, menus, tabs, and forms. Escape hatch: **Mantine** for data-heavy enterprise apps with complex multi-step forms, date pickers, and dense tables.
- **Interaction micro-primitives:** **Sonner** for stacked toasts, **Vaul** for mobile bottom-sheet drawers (`320–480px` side sheets on desktop), and **cmdk** for `Cmd+K` command palettes in `Operate` surfaces.
- **Charts and dashboards:** **Recharts** (or shadcn `Chart`) for custom SVG charts and **Tremor** for Tailwind-styled KPI blocks, sparklines, and analytics views.
- **Icons:** Use **`draw-icons`** when the product benefits from a bespoke, DNA-matched custom SVG icon set (outline, duotone, filled, or pixel) wired inline with `currentColor`; use **Tabler Icons** (`@tabler/icons-react`, `stroke={1.5}` or `1.75`, `data-icon` spacing) for fast standard UI icons.
- **Motion accents:** **Magic UI** sparingly (at most 1–2 focal accents on `Persuade` or `Experience` surfaces). Skip beams/marquees on `Operate` or `Read` screens.
- **Component workshop:** **Storybook** to verify `default`, `loading`, `empty`, `error`, `disabled`, dark/light, and `390px` mobile states in isolation.

## Step 5: Enforce the Anti-Slop, Anti-Clutter & Zero-Layout-Shift Floor

- Skip boxy bordered rectangles around every element, translucent/glassmorphic surfaces, dithered progress bars, rainbow status badges, eyebrow tag spam, cards nested inside cards, unrequested purple-to-blue gradients, neon glows, placeholder-only inputs, and generic 3-column icon grids.
- **Prevent layout shift (CLS = 0) from first paint:** Always set explicit `width`/`height` or `aspect-ratio` boxes on images, videos, and embeds; pair bundled `@font-face` rules with metric-matched fallback descriptors (`size-adjust`, `ascent-override`, `descent-override`) so fonts don't reflow on swap; use `tabular-nums` on live counters, prices, and timestamps; match skeleton dimensions to the final content height; and reserve space for async banners, badges, and toolbars so interactive targets never jump mid-click.
- Enforce baseline craft without announcing it: responsive down to `390px` mobile, `44px` touch targets, `16px` mobile input font size, visible keyboard focus rings, WCAG AA contrast, semantic headings (one `h1`, no skipped levels), `tabular-nums` on numbers, and `prefers-reduced-motion` support.
- Handle real states: `loading` (content-sized skeletons over spinners), `empty` (helpful copy + CTA), `error`, and inline form validation.

## Step 6: Refine and Verify (Bounded Loop)

1. Build the complete view first.
2. Run a `web-design-guidelines` audit pass, inspect real screenshots at desktop (`1440px`) and mobile (`390px`), and run a `fix-layout-shift` pass (cold cache + throttled load + clicking primary flows) for any multi-view or data-fetching web app.
3. Fix every visual, clutter, layout-shift, overflow, contrast, or alignment issue in one batch, confirm once, then stop.
