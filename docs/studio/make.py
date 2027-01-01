"""Write the brand files of the docs and the README from one of the ideas.

python docs/studio/make.py                        The chosen idea and palette, below
python docs/studio/make.py --idea rider --palette orange
... --browser PATH                                A headless Chromium, which also makes the PNG files
"""

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

from banner import banner
from ideas import IDEAS
from palettes import PALETTES, style
from shapes import at, eyes, fill

IDEA = "eyes"
PALETTE = "violet"
NAME = "tgrtmp"
TAGLINE = "Publish video to Telegram livestreams, from Python."
DOCS = Path(__file__).resolve().parents[1]
ASSETS = DOCS / "pages" / "assets"
THEME = DOCS / "theme"


def picture(browser, page, target, width, height):
    """Let a browser turn an SVG or a page into a PNG."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder, "page.html")
        file.write_text(
            "<!doctype html><meta charset=utf-8>"
            f"<style>body{{margin:0}}svg{{display:block}}</style>{page}",
            encoding="utf-8",
        )
        subprocess.run(
            [
                browser,
                "--no-sandbox",
                "--hide-scrollbars",
                "--disable-gpu",
                f"--window-size={width},{height}",
                "--default-background-color=00000000",
                "--virtual-time-budget=1000",
                f"--screenshot={target}",
                file.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=60,
        )


def solid(svg, colours):
    """Write the values of the variables into a drawing, some programs do not know them."""
    colours = dict(colours)
    while "var(" in svg:
        svg = re.sub(r"var\(--(\w+)\)", lambda match: colours[match[1]], svg)
    svg = re.sub(r'<path fill="transparent"[^>]*/>', "", svg)
    return re.sub(r"color-mix\(in srgb,(#\w+) (\d+)%,(#\w+)\)", mixed, svg)


def mixed(match):
    """The colour that a browser would mix."""
    first, second = (
        [
            int(c * (2 if len(c) == 1 else 1), 16)
            for c in re.findall(f"{'.' * (len(h) // 3)}", h[1:])
        ]
        for h in (match[1], match[3])
    )
    share = int(match[2]) / 100
    return "#" + "".join(
        f"{round(a * share + b * (1 - share)):02x}" for a, b in zip(first, second)
    )


def named(body, view, colours):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}" role="img" '
        f'aria-label="{NAME}">{solid(body, colours)}</svg>\n'
    )


def one_colour(draw, view, colour):
    """The whole logo in one colour. Its details are holes, so it fits any ground."""
    holes = ("cut", "face", "seam", "ground", "screen", "capdeep", "accdeep", "glass")
    marks = {
        name: "#000" if name in holes else "#fff" for name in PALETTES[PALETTE]["light"]
    }
    x, y, width, height = view.split()
    box = f'x="{x}" y="{y}" width="{width}" height="{height}"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}" role="img" aria-label="{NAME}">'
        f'<mask id="logo" maskUnits="userSpaceOnUse" {box}>{solid(draw(), marks)}</mask>'
        f'<rect {box} fill="{colour}" mask="url(#logo)"/></svg>\n'
    )


def icon(draw, view, colours, radius=0.24, room=0.74):
    x, y, width, height = map(float, view.split())
    scale = 512 * room / max(width, height)
    move = f"{256 - (x + width / 2) * scale:.2f} {256 - (y + height / 2) * scale:.2f}"
    return named(
        f'<rect width="512" height="512" rx="{512 * radius:g}" fill="var(--ground)"/>'
        f'<g transform="translate({move}) scale({scale:.4f})">{draw()}</g>',
        "0 0 512 512",
        colours,
    )


def button(colours):
    """The donate button: the plane drinks from the cup of cupofgram.pages.dev. It sits right under the banner."""
    words = Path(__file__).with_name("button.txt").read_text(encoding="utf-8").strip()
    css = (
        "@media (prefers-reduced-motion:no-preference){"
        ".eyes{transform-box:fill-box;transform-origin:center;animation:blink 5s infinite}"
        ".cup{transform-origin:40px 84px;animation:sip 5s ease-in-out infinite}}"
        "@keyframes blink{0%,54%,72%,100%{transform:none}58%,68%{transform:scaleY(.18)}}"
        "@keyframes sip{0%,48%,78%,100%{transform:none}56%,70%{transform:translate(-13px,-11px) rotate(-16deg)}}"
    )
    # Not quite the logo: the eyes sit higher to make room for the cup, which hides the cut corner
    who = (
        fill("M96 -62L-30 28L-24 82L8 46Z", "deep", 8)
        + fill("M96 -62L-104 0L-30 30L-4 40L40 68L61 68Z", "body", 10)
        + at(38, -14, eyes(-12.8, 0, 25.6))
    )
    cup = "M6 24Q6 17 13 17H67Q74 17 74 24V47.28Q74 50 72.62 52.35L56.61 79.56Q54 84 48.85 84H31.15Q26 84 23.39 79.56L7.38 52.35Q6 50 6 47.28Z"
    handle = "M70 28h9a12 12 0 0 1 0 24H64"
    body = (
        '<path fill="var(--ground)" stroke="var(--rail)" stroke-width="2" '
        'd="M10 1H1190A9 9 0 0 1 1199 10V88A27 27 0 0 1 1172 115H28A27 27 0 0 1 1 88V10A9 9 0 0 1 10 1Z"/>'
        f'<g transform="translate(40.6 6) scale(.9)">{at(358, 52, who, 0, 0.68)}'
        '<g transform="translate(382 62) scale(.52)"><g class="cup">'
        f'<path fill="none" stroke="var(--ground)" stroke-width="31" d="{handle}"/>'
        f'<path fill="var(--ground)" stroke="var(--ground)" stroke-width="23" stroke-linejoin="round" d="{cup}"/>'
        f'<path fill="none" stroke="#fff" stroke-width="8" d="{handle}"/><path fill="#fff" d="{cup}"/>'
        '<path fill="var(--body)" d="M38.11 30.96Q40 25 41.89 30.96L44.88 40.4Q45.29 41.71 46.6 42.12L56.04 45.11Q62 47 56.04 48.89L46.6 51.88Q45.29 52.29 44.88 53.6L41.89 63.04Q40 69 38.11 63.04L35.12 53.6Q34.71 52.29 33.4 51.88L23.96 48.89Q18 47 23.96 45.11L33.4 42.12Q34.71 41.71 35.12 40.4Z"/>'
        f'</g></g></g><path fill="#fff" transform="translate(448 73)" d="{words}"/>'
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="116" viewBox="0 0 1200 116" '
        'role="img" aria-label="Buy me a cup of Gram"><title>Buy me a cup of Gram</title>'
        f"<style>{css}</style>{solid(body, colours)}</svg>\n"
    )


def card(draw, view, mark, mark_view, colours):
    """What a shared link shows, 1200 by 630."""
    font = (THEME / "fonts" / "readex-pro.woff2").as_uri()
    return (
        f"<style>@font-face{{font-family:Readex;src:url({font});font-weight:160 700}}"
        "body>div{position:relative;overflow:hidden;width:1200px;height:630px;box-sizing:border-box;padding:76px 84px;display:flex;flex-direction:column;"
        "justify-content:space-between;background:var(--ground);color:var(--ink);font-family:Readex}"
        "svg{height:250px;width:auto;align-self:start;margin-left:-10px}"
        ".big{position:absolute;right:64px;top:150px;height:330px}"
        "p{margin:0;font-size:48px;line-height:1.25;letter-spacing:-.03em;font-weight:500;max-width:12em}</style>"
        f'<div style="{style(colours)}"><svg viewBox="{view}">{draw()}</svg><p>{TAGLINE}</p>'
        f'<svg class="big" viewBox="{mark_view}">{mark()}</svg></div>'
    )


def brand(browser):
    _, _, logo, view, mark, mark_view = IDEAS[IDEA]
    colours = PALETTES[PALETTE]
    light, dark, ground = colours["light"], colours["dark"], colours["brand"]
    folder = ASSETS / "brand"
    folder.mkdir(parents=True, exist_ok=True)
    still = {
        f"{NAME}-logo.svg": named(logo(), view, light),
        f"{NAME}-logo-dark.svg": named(logo(), view, dark),
        f"{NAME}-logo-on-colour.svg": named(logo(), view, ground),
        f"{NAME}-logo-black.svg": one_colour(logo, view, "#000"),
        f"{NAME}-logo-white.svg": one_colour(logo, view, "#fff"),
        f"{NAME}-mark.svg": named(mark(), mark_view, light),
        f"{NAME}-icon.svg": icon(mark, mark_view, ground),
        f"{NAME}-avatar.svg": icon(mark, mark_view, ground, radius=0, room=0.64),
        "readme.svg": solid(banner(IDEA, IDEAS[IDEA], radius=28, foot=10), ground)
        + "\n",
        "readme-button.svg": button(dark),
    }
    for name, text in still.items():
        folder.joinpath(name).write_text(text, encoding="utf-8")
    ASSETS.joinpath("favicon.svg").write_text(
        icon(mark, mark_view, ground, room=0.86), encoding="utf-8"
    )

    note = "{# Written by docs/studio/make.py #}\n"
    for name, draw, box in (("logo", logo, view), ("mark", mark, mark_view)):
        shape = "wordmark" if name == "logo" else "mark"
        THEME.joinpath(f"{name}.html").write_text(
            f'{note}<svg class="{shape}" viewBox="{box}" aria-hidden="true">{draw()}</svg>\n',
            encoding="utf-8",
        )
    main, night, accent = colours["swatch"]

    def rule(selector, day):
        pairs = (f"--{key}: light-dark({day[key]}, {dark[key]})" for key in day)
        return f"{selector} {{ {'; '.join(pairs)}; }}\n"

    THEME.joinpath("css/brand.css").write_text(
        "/* Written by docs/studio/make.py */\n"
        f":root {{ --brand: {main}; --dark: {night}; --accent: {accent}; --strong: {light['deep']}; }}\n"
        + rule(".wordmark, .mark", light)
        + rule(".on-home .top .wordmark, .hero .mark, .board .mark", ground),
        encoding="utf-8",
    )
    Path(__file__).with_name("brand.json").write_text(
        json.dumps(
            {"brand": main, "dark": night, "accent": accent, "name": colours["name"]}
        )
        + "\n",
        encoding="utf-8",
    )
    if not browser:
        return
    for name, target, size in (
        (f"{NAME}-icon.svg", folder / f"{NAME}-icon.png", 512),
        (f"{NAME}-avatar.svg", folder / f"{NAME}-avatar.png", 512),
        (None, ASSETS / "apple-touch-icon.png", 180),
    ):
        svg = (
            still[name] if name else icon(mark, mark_view, ground, radius=0, room=0.74)
        )
        svg = svg.replace("<svg ", f'<svg width="{size}" height="{size}" ', 1)
        picture(browser, svg, target, size, size)
    picture(
        browser,
        card(logo, view, mark, mark_view, ground),
        folder / "social-card.png",
        1200,
        630,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--idea", choices=IDEAS, default=IDEA)
    parser.add_argument("--palette", choices=PALETTES, default=PALETTE)
    parser.add_argument("--browser")
    options = parser.parse_args()
    IDEA, PALETTE = options.idea, options.palette
    brand(options.browser)
