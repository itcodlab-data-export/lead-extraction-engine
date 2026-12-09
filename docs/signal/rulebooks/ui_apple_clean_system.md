# Rulebook: UI - Apple White Clean, 0% Claude/default-AI look

Full tokens in `docs/signal/DESIGN_SYSTEM.md`. Enforced by `tools/signal/guard_rules.py` (static) and Playwright (rendered).

Must: `#F5F5F7` canvas, `#FFFFFF` cards, 1px `#E5E5EA` hairlines, 12-16px radii, 24-32px padding, ink `#1D1D1F/#6E6E73/#86868B`, primary `#0071E3` (hover `#0077ED`), semantic `#34C759/#FF9F0A/#FF3B30`, tabular-nums mono for numbers, 1.5px stroke icons, frosted nav `bg-white/80 backdrop-blur-xl`.

Banned (CI fails):
- Blinking/pulsing anything: `animate-ping`, `animate-pulse`, `@keyframes blink|pulse|ping`, radar/beacon classes. Running state = static pill or thin linear progress bar.
- Claude/Anthropic palette & motifs: `#FAF9F6`, `#F5F4EF`, `#D97757`, `#CC785C`, the words Claude/Anthropic/"AI magic" in UI copy, `Sparkles`/`Wand2` icons, serif chat headings.
- Purple/violet/fuchsia/neon gradients (`from-purple-`, `via-purple-`, `to-purple-`, `bg-purple-`, `from-violet-`, `from-fuchsia-`, `bg-indigo-600`).
- Raw `<button>`, `<input>`, `<table>` outside `apps/web/src/components/ui/`.
- Emoji headers, hardcoded mock data (all data via `apps/web/src/lib/api.ts`).
