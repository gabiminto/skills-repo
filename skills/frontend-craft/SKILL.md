---
name: frontend-craft
description: Design, build, critique, and polish production-grade web interfaces with an opinionated component stack (Tailwind CSS, shadcn/ui, Radix UI, Tabler Icons, Sonner, Vaul, cmdk, Recharts/Tremor, Magic UI, Mantine, daisyUI, Storybook) and anti-slop craft principles. Use whenever the user asks to build, redesign, style, audit, or polish a website, landing page, web app, dashboard, UI component, or design system.
---

# Frontend Craft

Build distinctive, accessible, production-grade web interfaces using a clear design mode, an opinionated component stack with explicit escape hatches, and bounded visual verification.

## When to Use

- Building a new landing page, web app, dashboard, or interactive component
- Redesigning, auditing, or polishing an existing UI to remove generic AI defaults
- Choosing UI primitives, charts, icons, drawers, command palettes, or motion accents
- Setting up isolated component states and visual checks in Storybook

## Step 1: Pick the Surface Mode

Choose one mode based on the surface being built (not the company). The mode decides whether expression or scanability wins when they conflict:

- **Persuade** (landing pages, marketing, portfolios): Commit to one memorable focal point, bold typography, and generous whitespace. Spend boldness in one place and keep surrounding elements quiet.
- **Operate** (dashboards, admin tools, forms, SaaS apps): Optimize for speed, clarity, keyboard navigation, dense scanability, and predictable patterns. Zero gratuitous decoration.
- **Read** (docs, blogs, articles, changelogs): Optimize for reading measure (60-72ch), typographic hierarchy, calm contrast, and clean code/table formatting.
- **Experience** (interactive showcases, creative tools): Prioritize tactile interaction feedback, purposeful motion, and spatial craft.

## Step 2: Write a Short Design Plan Before Coding

For any new page or major redesign, write a compact plan first (or record it in `DESIGN.md` / `PRODUCT.md` if the repo uses them):

1. **Subject, audience, and primary job:** One sentence on who uses this and what they must accomplish.
2. **Tokens:** 4-6 named semantic colors (prefer OKLCH or HSL CSS custom properties for clean light/dark contrast), 1-2 typeface roles (avoid defaulting to Inter everywhere unless the project already standardizes on it), and a consistent spacing/radius scale.
3. **Focal point:** Name the single visual or interactive element that carries the page's character.
4. **Stack choice:** Pick the default stack below unless an escape hatch clearly fits better.

## Step 3: Apply the Opinionated Stack

Use one clean default stack rather than mixing competing libraries. Read `references/stack-guide.md` for full component patterns and escape hatches.

- **Styling foundation:** Use **Tailwind CSS** with semantic CSS variables (`--bg`, `--surface`, `--text`, `--accent`, `--border`). Escape hatch: use **daisyUI** for lightweight non-React / plain-HTML Tailwind apps that need instant semantic themes.
- **Core UI primitives:** Use **shadcn/ui** on top of **Radix UI Primitives** for accessible dialogs, popovers, menus, tabs, and keyboard focus management while owning the component code. Escape hatch: use **Mantine** for data-heavy enterprise apps with complex multi-step forms, date pickers, and dense tables where building from scratch is slow.
- **Interaction micro-primitives:** Use **Sonner** for stacked toast notifications, **Vaul** for mobile bottom-sheet drawers (instead of cramped modals on small viewports), and **cmdk** for `Cmd+K` command palettes in `Operate` surfaces.
- **Charts and dashboards:** Use **Recharts** for custom SVG charts and **Tremor** for fast, Tailwind-styled KPI cards, sparklines, and analytics blocks.
- **Icons:** Use **Tabler Icons** with a consistent stroke weight (`stroke={1.75}` or `2`) so every icon shares the same optical density.
- **Motion accents:** Use **Magic UI** sparingly (at most 1-2 focal accents on `Persuade` or `Experience` surfaces). Avoid animated beams, marquees, or glow effects on `Operate` or `Read` screens.
- **Component workshop:** Use **Storybook** when building reusable design-system components to verify `default`, `loading`, `empty`, `error`, `disabled`, dark/light, and mobile states in isolation.

## Step 4: Enforce the Anti-Slop Quality Floor

Avoid default AI templates unless the user explicitly asks for them:

- Skip unrequested purple-to-blue gradients, neon glow borders, cards nested inside cards, gray text on colored fills, identical 3-column icon-tile grids, and ALL-CAPS eyebrow labels paired with arrows on every button.
- Ensure every interactive screen meets a baseline quality floor without announcing it: responsive down to 390px mobile, 44px touch targets, visible keyboard focus rings, WCAG AA text contrast, semantic HTML headings (no skipped levels), and `prefers-reduced-motion` support.
- Handle real states: every data view needs `loading`, `empty`, and `error` states, and every form needs inline validation and clear disabled/submitting states.

## Step 5: Refine and Verify (Bounded Loop)

Use targeted refinement passes when iterating on existing UI (borrowed from Impeccable's steering vocabulary):

- **Direction:** `bolder` (amplify safe layouts), `quieter` (tone down noisy UI), `distill` (cut unneeded elements), `typeset` (fix scale and hierarchy), `layout` (fix spacing rhythm).
- **Review and finish:** `critique` (UX hierarchy review), `audit` (accessibility, contrast, responsive, performance), `harden` (overflow, i18n, edge cases), `polish` (final alignment and micro-interaction pass).

Verify visually in a bounded pass:

1. Build the complete view first.
2. Render and inspect real screenshots at both desktop (1440px) and mobile (390px) viewports in one batched check.
3. Fix every visual, overflow, contrast, or alignment issue in one batch, confirm once, then stop. Do not run open-ended self-QA loops.

## Gotchas

- Never mix Mantine, daisyUI, and shadcn/ui in the same app; pick one primary component system and stick to it.
- Never replace Radix UI accessibility (focus traps, Escape handling, ARIA roles) with custom `div` click handlers.
- Always check mobile drawers with Vaul at 390px so sticky footers, safe areas (`env(safe-area-inset-bottom)`), and `16px` input font sizes (preventing iOS Safari zoom) work cleanly.
- Read `references/stack-guide.md` when you need exact selection criteria or reference links for any library in the stack.
