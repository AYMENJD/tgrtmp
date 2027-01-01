"""Fill the home page, and the values that change with a release in every page."""

import html
import json
import re
from datetime import date
from pathlib import Path
from runpy import run_path

import tomllib
from properdocs.exceptions import PluginError
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer

DOCS = Path(__file__).parent.parent
SNIPPETS = DOCS / "snippets"
VERSION = run_path(str(DOCS.parent / "tgrtmp" / "_version.py"))["__version__"]
PROJECT = tomllib.loads((DOCS.parent / "pyproject.toml").read_text(encoding="utf-8"))[
    "project"
]
INSTALL = f"pip install {'--pre ' if re.search('[a-z]', VERSION) else ''}tgrtmp"

SCENES = (
    ("player", "Pause and mute"),
    ("playlist", "Playlist"),
    ("loop", "Loop"),
    ("drop", "Lost connection"),
)
CONTAINERS = ("mp4", "mkv", "ts", "mov", "webm", "avi", "flv")
VIDEO = ("H.264", "H.265", "VP9", "AV1")
AUDIO = ("AAC", "MP3", "Opus", "AC-3", "none")
BOARD = (
    (
        ("A movie from a file", "getting-started/quickstart/"),
        ("A movie in the wrong format", "guides/files/"),
    ),
    (
        ("A channel that never ends", "guides/looping/"),
        ("A list of videos", "guides/playlists/"),
    ),
    (
        ("Another livestream", "guides/live-sources/"),
        ("Whatever FFmpeg can read", "guides/live-sources/#anything-ffmpeg-can-read"),
    ),
    (
        ("Files that my users send", "guides/untrusted-files/"),
        ("Buttons in a bot", "guides/recipes/"),
    ),
    (("Frames that I made myself", "guides/low-level/"),),
)


def read(name):
    return json.loads((SNIPPETS / f"{name}.json").read_text(encoding="utf-8"))


def mark():
    return re.sub(
        r"\{#.*?#\}\s*", "", (DOCS / "theme" / "mark.html").read_text(encoding="utf-8")
    ).strip()


def install():
    return (
        '<div class="install highlight no-copy"><pre><code>'
        f'<span class="prompt" aria-hidden="true">$ </span>{INSTALL}</code></pre>'
        f'<button type="button" class="install-copy" data-copy="{INSTALL}">Copy</button></div>'
    )


def code_lines(source):
    marked = highlight(source, PythonLexer(), HtmlFormatter(nowrap=True)).rstrip("\n")
    return "".join(
        f'<span class="ln" data-n="{number}">{line or " "}\n</span>'
        for number, line in enumerate(marked.split("\n"), 1)
    )


def stage():
    demo = read("demo")
    for scene in demo.values():
        # A loop that waits runs the same lines again and again: keep the times when a new line is reached
        lines, seen = [], set()
        for at, line in scene["lines"]:
            if line not in seen:
                seen.add(line)
                lines.append([at, line])
        scene["lines"] = lines
        del scene["logs"]
    tabs, panels = [], []
    for index, (name, title) in enumerate(SCENES):
        source = (SNIPPETS / "demo" / f"{name}.py").read_text(encoding="utf-8")
        tabs.append(
            f'<button type="button" role="tab" id="stage-tab-{name}" data-name="{name}" aria-controls="stage-{name}"'
            f' aria-selected="{str(not index).lower()}"{" tabindex=-1" if index else ""}>{title}</button>'
        )
        panels.append(
            f'<div role="tabpanel" id="stage-{name}" class="code highlight no-copy" aria-labelledby="stage-tab-{name}"'
            f' tabindex="0"{" hidden" if index else ""}><pre><code>{code_lines(source)}</code></pre></div>'
        )
    data = json.dumps(demo, separators=(",", ":")).replace("</", "<\\/")
    clouds = "".join(
        f'<i class="cloud" style="top:{top}%;scale:{scale}"></i>'
        for top, scale in ((22, 0.8), (64, 1), (40, 0.55))
    )
    lanes = "".join(
        f'<span>{title}</span><svg class="{lane}" viewBox="0 0 190 20" preserveAspectRatio="none" role="img" '
        f'aria-label="{title} that the server received over time"></svg>'
        for lane, title in (("video", "Video"), ("audio", "Sound"))
    )
    return (
        '<section class="stage" data-tabs data-state="off" aria-label="Programs written with tgrtmp">'
        f'<div class="stage-tabs" role="tablist" aria-label="Examples">{"".join(tabs)}</div>'
        f'<div class="stage-code">{"".join(panels)}</div>'
        f'<div class="deck"><div class="screen">{clouds}{mark()}<span class="badge">Offline</span><span class="sign" hidden></span></div>'
        '<div class="seek"><b>movie.mp4</b><span>at 0.0 s</span></div>'
        f'<div class="lanes">{lanes}</div>'
        '<div class="deck-keys"><button type="button" class="play" aria-pressed="false">'
        '<svg viewBox="0 0 20 20" aria-hidden="true"><path class="fill go" d="M5.5 3.2v13.6L17 10z"/>'
        '<path class="fill stop" d="M5 4h3.6v12H5zM11.4 4H15v12h-3.6z"/></svg><span>Play the recording</span></button>'
        '<span class="deck-time"><b>0.0</b> of <i style="font-style:normal">19.0</i> s</span></div></div>'
        '<p class="stage-note">Each program was run against a test server. The bars are the frames it received, '
        "the picture above them is drawn.</p>"
        f'<script type="application/json" class="demo-data">{data}</script></section>'
    )


def costs(tool, kind="mp4"):
    return {row[2]: row for row in read("speed")["rows"] if row[:2] == [tool, kind]}


def cost():
    data = read("speed")
    rows = costs("tgrtmp")
    most = max(row[3] for row in rows.values())
    items = "".join(
        f'<li><span class="name">{channels} channel{"s" if channels > 1 else ""}<small>{row[4]} MB of memory</small></span>'
        f'<span class="bar"><i style="--part:{row[3] / most:.4f}"></i><b>{row[3]:.1f}%</b></span></li>'
        for channels, row in rows.items()
    )
    return (
        '<div class="cost"><p>Processor time, in percent of one core</p>'
        f'<ol>{items}</ol><p class="note">One Python process that publishes MP4 files of 720p and {data["mbit"]} Mbit/s, '
        f'measured on {html.escape(data["machine"])}. <a href="guides/performance/">How it was measured</a></p></div>'
    )


def choices(name, legend, options, chosen):
    items = "".join(
        f'<label><input type="radio" name="{name}" value="{option}"{" checked" if option == chosen else ""}>'
        f"<span>{'No sound' if option == 'none' else option}</span></label>"
        for option in options
    )
    return f"<fieldset><legend>{legend}</legend>{items}</fieldset>"


def files():
    data = json.dumps(read("files"), separators=(",", ":"))
    return (
        '<form class="fix">'
        + choices("container", "File", CONTAINERS, "mkv")
        + choices("video", "Video", VIDEO, "H.264")
        + choices("audio", "Sound", AUDIO, "AC-3")
        + '<output aria-live="polite"></output>'
        + f'<script type="application/json">{data}</script></form>'
    )


def board():
    rows = "".join(
        '<div class="row">'
        + "".join(f'<a href="{url}">{html.escape(text)}</a>' for text, url in row)
        + "</div>"
        for row in BOARD
    )
    return f'{mark()}<div class="board-text"><h2>What do you want to stream?</h2><nav aria-label="Guides">{rows}</nav></div>'


def speed_table():
    rows = []
    for name, tool in (("tgrtmp", "tgrtmp"), ("`ffmpeg -re -c copy`", "ffmpeg")):
        for kind in ("mp4", "ts"):
            for channels, row in costs(tool, kind).items():
                rows.append(
                    f"| {name} | {kind.upper()} | {channels} | {row[3]:.1f}% | {row[4]} MB |"
                )
    return "\n".join(
        [
            "| Publisher | File | Channels | Processor | Memory |",
            "| --- | --- | --- | --- | --- |",
            *rows,
        ]
    )


def files_table():
    """What can be published without converting it, and what needs what."""
    data = read("files")
    ready = [name.split("/") for name, command in data.items() if not command]
    rows = [
        f"| {c.upper()} | {v} | {'No sound' if a == 'none' else a} |"
        for c, v, a in ready
    ]
    return "\n".join(["| File | Video | Sound |", "| --- | --- | --- |", *rows])


def recipe(name):
    return (SNIPPETS / "recipes" / f"{name}.py").read_text(encoding="utf-8").strip()


PARTS = {
    "install": install,
    "mark": mark,
    "stage": stage,
    "cost": cost,
    "files": files,
    "board": board,
}


def values():
    data = read("speed")
    one, many = costs("tgrtmp")[1], costs("tgrtmp")[25]
    return {
        "install": INSTALL,
        "version": VERSION,
        "python": PROJECT["requires-python"].removeprefix(">="),
        "machine": data["machine"],
        "measured_version": data["tgrtmp"],
        "measured_python": data["python"],
        "mbit": str(data["mbit"]),
        "bare": str(data["bare"]),
        "channels": "25",
        "cpu_one": f"{one[3]:.1f}",
        "cpu_many": f"{many[3]:.0f}",
        "memory_one": str(one[4]),
        "memory_many": str(many[4]),
        "speed_table": speed_table(),
        "files_table": files_table(),
        **{name: recipe(name) for name in ("bot", "relay")},
    }


def on_config(config):
    config.copyright = (
        f"© {date.today().year} {PROJECT['authors'][0]['name']}, {PROJECT['license']}"
    )
    config.extra |= json.loads(
        (DOCS / "studio" / "brand.json").read_text(encoding="utf-8")
    )
    return config


def on_page_content(content, page, config, files):
    """The parts are added after Markdown ran, it would change their HTML."""

    def fill(match):
        name = match.group(1)
        if name not in PARTS:
            raise PluginError(f"{page.file.src_uri} asks for an unknown part: {name}")
        return PARTS[name]()

    return re.sub(r"<!-- home:([\w-]+) -->", fill, content)


def on_page_markdown(markdown, page, config, files):
    known = values()

    def fill(match):
        name = match.group(1)
        if name not in known:
            raise PluginError(f"{page.file.src_uri} asks for an unknown value: {name}")
        return known[name]

    return re.sub(r"\{\{ (\w+) \}\}", fill, markdown)
