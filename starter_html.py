"""Render a self-contained starter page from style tokens."""
import html
import re

from compliance.validator import load_guardrails

ARCHETYPES = {
    "sketch": ".card, .hero {border: 2px dashed var(--border); border-radius: 3% 5% 4% 6%; transform: rotate(-.4deg)}",
    "retro-os": ".card, .hero {border: 3px solid var(--border); box-shadow: 5px 5px 0 var(--border); border-radius: 0}",
    "poster-dark": "h1 {color: transparent; -webkit-text-stroke: 2px var(--text); text-transform: uppercase}",
    "handheld": ".card {background: #ffdf39; color: #171717; border: 3px solid #171717; border-radius: 24px; transform: rotate(-1deg)}",
    "museum-dark": ".hero {border-left: 10px solid #b83224; padding-left: 2rem} h1 {font-family: Georgia, serif}",
    "brutal": ".card, .hero {border: 3px solid #000; box-shadow: 8px 8px 0 #000; border-radius: 0}",
    "swiss": ".cards {gap: 0} .card {border-radius: 0; border-width: 1px} h1 {letter-spacing: -.06em}",
    "glass": ".card {background: color-mix(in srgb, var(--surface) 75%, transparent); backdrop-filter: blur(12px)}",
    "pixel": ".card, .hero {border: 3px solid var(--border); border-radius: 0; box-shadow: 6px 6px 0 var(--accent)}",
    "terminal": "body {font-family: monospace} .card {border-radius: 0} h1::before {content: '> '}",
    "bento": ".card:first-child {grid-column: span 2} .card {border-radius: 24px}",
    "paper": "body {font-family: Georgia, serif} .card {box-shadow: 0 3px 12px #0002}",
    "ink": "body {font-family: Georgia, serif} .card {border-width: 0 0 1px; border-radius: 0}",
    "editorial": "h1 {font-family: Georgia, serif; letter-spacing: -.04em} .card {border-radius: 0; border-width: 1px 0 0}",
    "tactical": "body {font-family: monospace} .card {border-radius: 0; border-left: 4px solid var(--accent)}",
    "sidebar-dark": ".card, .hero {border: 1px solid var(--border); border-radius: 16px; transition: transform .22s ease, border-color .22s ease} .card:hover {transform: translateY(-2px); border-color: var(--accent)}",
    "cloud-bento": "body {background: radial-gradient(circle at 50% 0, #dceaff, var(--bg) 45%, #fff)} .card, .hero {border-radius: 20px; border: 1px solid var(--border); box-shadow: 0 8px 24px #0f172a0d} h1 {font-family: Georgia, serif; font-style: italic}",
    "swiss-editorial": ".cards {gap: 0} .card, .hero {border-radius: 0; border: 1px solid var(--border)} h1 {letter-spacing: -.05em; font-weight: 900}",
}
DEFAULTS = {"bg": "#f5f5f5", "surface": "#ffffff", "text": "#171717",
            "muted": "#666666", "accent": "#325cd8", "border": "#cccccc"}


def render_starter_html(style: dict, project_goal: str = "") -> str:
    escape = lambda value: html.escape(str(value), quote=True)
    palette = style.get("palette") if isinstance(style.get("palette"), dict) else {}
    tokens = []
    for key, fallback in DEFAULTS.items():
        value = palette.get(key, fallback)
        value = value if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) else fallback
        tokens.append(f"--{key}: {value};")
    name = escape(style.get("name") or "Your project")
    goal = escape(project_goal or style.get("summary") or "Build something meaningful.")
    archetype = style.get("layout_archetype")
    extra = ARCHETYPES.get(archetype, "") if isinstance(archetype, str) else ""
    footer = escape(load_guardrails()["mandatory_prompt_footer"]).replace("--", "-&#45;")
    variables = " ".join(tokens)
    return f'''<!-- {footer} -->
<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name}</title><style>
:root {{ {variables} }}
* {{ box-sizing: border-box }} body {{ margin: 0; background: var(--bg); color: var(--text); font-family: system-ui, sans-serif; line-height: 1.5 }}
header, main, footer {{ width: min(1100px, 90%); margin: auto }} header, footer {{ padding: 2rem 0 }}
header {{ border-bottom: 1px solid var(--border); font-weight: 700 }} .hero {{ margin: 4rem 0; padding: 2rem; background: var(--surface) }}
h1 {{ font-size: clamp(2.5rem, 8vw, 6rem); line-height: 1; margin: 0 0 1rem }} .hero p {{ color: var(--muted); max-width: 60ch }}
a {{ color: var(--accent) }} .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 1rem }}
.card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 1.5rem }}
footer {{ margin-top: 4rem; border-top: 1px solid var(--border); color: var(--muted) }} {extra}
@media (max-width: 600px) {{ .card:first-child {{ grid-column: auto }} }}
</style></head><body><header>{name}</header><main><section class="hero"><h1>{name}</h1><p>{goal}</p><a href="#features">Explore features</a></section>
<section id="features" aria-label="Features"><h2>Features</h2><div class="cards">
<article class="card"><h3>Discover</h3><p>Introduce your idea.</p></article><article class="card"><h3>Create</h3><p>Show what makes it useful.</p></article><article class="card"><h3>Connect</h3><p>Invite people to take part.</p></article>
</div></section></main><footer>{name}</footer></body></html>'''
