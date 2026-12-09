# DESIGN SYSTEM - Apple White Clean Editorial + 0% Claude UI Ban Contract

## Tokens (`apps/web/src/app/globals.css` CSS variables + `tailwind.config.ts`)
| Token | Value |
|---|---|
| canvas | `#F5F5F7` |
| surface (cards, sheets, dialogs) | `#FFFFFF` |
| hairline | `1px solid #E5E5EA` |
| ink primary / secondary / tertiary | `#1D1D1F` / `#6E6E73` / `#86868B` |
| primary (CTA) / hover | `#0071E3` / `#0077ED` |
| success / warning / danger | `#34C759` / `#FF9F0A` / `#FF3B30` (used as calm tints, 10-12% backgrounds) |
| radius | 12px (controls), 16px (cards) |
| padding | 24px (cards), 32px (page sections) |
| shadow | `0 1px 2px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)` |
| nav | `bg-white/80 backdrop-blur-xl`, bottom hairline |
| font | `-apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Inter", sans-serif` |
| numbers | `"SF Mono", "JetBrains Mono", ui-monospace` + `tabular-nums` for credits, counts, timers |
| icons | lucide-react, `strokeWidth={1.5}` |
| motion | subtle spring (framer-motion, stiffness 300-400, damping 30), no looping animation |

## Components
All primitives live in `apps/web/src/components/ui/` (shadcn base, re-tokenised). Screens use only these (no raw `<button>/<input>/<table>`).
- Status pill: static, tinted background + dot without animation. 15 campaign states map to neutral/blue/green/amber/red.
- Progress: thin 4px linear bar, `#0071E3` on `#E5E5EA`.
- Tables: TanStack Table, hairline row dividers, sticky header, tabular-nums.
- Charts: Recharts, monochrome greys + one `#0071E3` series.

## 0% Claude / default-AI ban (static guard + Playwright)
See `rulebooks/ui_apple_clean_system.md`. Playwright asserts on every screen at 1440x900 and 375x812: body/canvas colour is `#F5F5F7` or `#FFFFFF`, no element with `animate-ping`/`animate-pulse` class or a running infinite CSS animation, no banned colours in computed styles, no banned words in visible text, no horizontal overflow, zero console/page errors.
