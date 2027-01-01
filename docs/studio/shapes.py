"""Letters and paper planes. Letters are 136 high with strokes of 34, like in Pytdbot, aioasr and aiomt.

Colours are CSS variables, so one drawing works on every ground and in every palette:
body the mark, ink the letters, cut the ground, face details on the mark, deep a shaded fold, acc the accent.
"""

GHOST = "M0 68A68 68 0 1 1 68 136C46 136 35 145 34 166V204H0Z"  # The p of Pytdbot
EYE = "a7.5 7.5 0 0 1 15 0v19a7.5 7.5 0 0 1-15 0z"
PLANE = (  # The paper plane of aioasr, 543 by 450 around (460, 526)
    "M226.328 494.722C372.089 431.217 469.285 389.35 517.917 369.122C656.773 311.367 685.625 "
    "301.335 704.431 301.004C708.568 300.931 717.816 301.956 723.806 306.817C728.865 310.921 "
    "730.257 316.466 730.923 320.357C731.589 324.249 732.418 333.114 731.759 340.041C724.234 "
    "419.102 691.675 610.965 675.111 699.515C668.102 736.984 654.301 749.548 640.941 "
    "750.777C611.905 753.449 589.856 731.588 561.733 713.153C517.727 684.306 492.866 666.349 "
    "450.15 638.2C400.784 605.669 432.786 587.789 460.919 558.569C468.282 550.921 596.215 434.556 "
    "598.691 424C599.001 422.68 599.288 417.759 596.365 415.16C593.441 412.562 589.126 413.45 "
    "586.012 414.157C581.599 415.159 511.298 461.625 375.11 553.556C355.155 567.259 337.081 "
    "573.935 320.887 573.585C303.034 573.199 268.693 563.491 243.164 555.192C211.851 545.014 "
    "186.964 539.633 189.132 522.346C190.26 513.343 202.659 504.135 226.328 494.722Z"
)
X = {
    "t": 0,
    "g": 86,
    "r": 240,
    "t2": 334,
    "m": 422,
    "p": 640,
}  # Where the letters of the name start


def at(x, y, body, turn=0, scale=1, name=""):
    name = f' class="{name}"' if name else ""
    turn = f" rotate({turn})" if turn else ""
    scale = f" scale({scale:g})" if scale != 1 else ""
    return f'<g{name}><g transform="translate({x:g} {y:g}){turn}{scale}">{body}</g></g>'


def line(d, width=34, colour="ink", extra=""):
    return f'<path fill="none" stroke="var(--{colour})" stroke-width="{width}"{extra} d="{d}"/>'


def fill(d, colour="ink", soft=0):
    edge = (
        f' stroke="var(--{colour})" stroke-width="{soft}" stroke-linejoin="round"'
        if soft
        else ""
    )
    return f'<path fill="var(--{colour})"{edge} d="{d}"/>'


def dot(x, y, r, colour="ink"):
    return f'<circle cx="{x:g}" cy="{y:g}" r="{r:g}" fill="var(--{colour})"/>'


def letter(name, colour="ink"):
    if name in ("t", "t2"):
        return fill(
            "M14 -44H48V2H74V36H48V86a16 16 0 0 0 16 16H74V136H64a50 50 0 0 1-50-50V36H0V2H14Z",
            colour,
        )
    return {
        "g": line(
            "M119 0V144a43 43 0 0 1-43 43H22M119 68a51 51 0 1 1-102 0a51 51 0 1 1 102 0",
            34,
            colour,
        ),
        "r": line("M17 0v136M17 72a55 55 0 0 1 55-55h10", 34, colour),
        "m": line(
            "M17 0v136M17 64a42 47 0 0 1 84 0v72M101 64a42 47 0 0 1 84 0v72", 34, colour
        ),
        "p": line("M17 0V204M119 68a51 51 0 1 1-102 0a51 51 0 1 1 102 0", 34, colour),
    }[name]


def word(*skip, **moved):
    """The letters of the name, without the ones an idea draws itself."""
    return "".join(
        f'<g class="l l{i}">{at(x + moved.get(name, 0), 0, letter(name))}</g>'
        for i, (name, x) in enumerate(X.items())
        if name not in skip
    )


def eyes(x=52, y=56, gap=40, colour="face"):
    return f'<g class="eyes">{fill(f"M{x - 7.5:g} {y}{EYE}M{x + gap - 7.5:g} {y}{EYE}", colour)}</g>'


def ghost(look=(0, 0), extra=""):
    return fill(GHOST, "body") + at(*look, eyes()) + extra


def plane(x, y, width, colour="ink", turn=0, gap=0, name="plane"):
    """The plane as one flat shape. It points up and to the right; turn=38 makes it point right."""
    scale = width / 543
    edge = (
        f' stroke="var(--cut)" stroke-width="{2 * gap / scale:.0f}" stroke-linejoin="round" paint-order="stroke"'
        if gap
        else ""
    )
    return at(
        x,
        y,
        f'<path fill="var(--{colour})"{edge} transform="scale({scale:.4f}) translate(-460 -526)" d="{PLANE}"/>',
        turn,
        name=name,
    )


def folded(x, y, width, light="body", dark="deep", turn=0, name="plane", over=""):
    """A plane with its folds, 200 wide. The nose is at the upper right."""
    return at(
        x,
        y,
        fill("M96 -62L-30 28L-24 82L4 44Z", dark, 6)
        + fill("M96 -62L-98 2L-32 28Z", light, 8)
        + fill("M96 -62L-6 40L58 74Z", light, 8)
        + over,
        turn,
        width / 200,
        name,
    )


def dart(x, y, width, light="body", dark="deep", turn=0, name="plane"):
    """A plane from above that points right, 170 wide."""
    return at(
        x,
        y,
        fill("M96 0L-66 62L-40 0Z", dark, 8) + fill("M96 0L-66 -62L-40 0Z", light, 8),
        turn,
        width / 170,
        name,
    )
