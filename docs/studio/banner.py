"""The banner of the README, one SVG that moves without scripts. It stands still for people who turned motion off."""

MOVES = """
@keyframes hover{50%{transform:translate(4px,-9px)}}
@keyframes bob{50%{transform:translateY(-7px)}}
@keyframes blink{0%,46%,50%,93%,97%,100%{transform:none}48%,95%{transform:scaleY(.12)}}
@keyframes wave{0%,100%{opacity:.15}30%,60%{opacity:1}}
@keyframes run{to{stroke-dashoffset:-42px}}
@keyframes holes{to{stroke-dashoffset:-34px}}
@keyframes clap{0%,70%,82%,100%{transform:none}76%{transform:rotate(15deg)}}
@keyframes turn{to{transform:rotate(360deg)}}
@keyframes done{0%{stroke-dasharray:8 200}92%,100%{stroke-dasharray:94 200}}
@keyframes handle{0%{transform:translateX(-54%)}92%,100%{transform:translateX(32%)}}
@keyframes flap{50%{transform:rotate(-9deg) scaleX(.93)}}
@keyframes flag{50%{transform:skewY(1.2deg)}}
@keyframes pulse{50%{transform:scale(1.05)}}
@keyframes cross{0%{transform:translate(-260px,90px);opacity:0}14%,100%{transform:none;opacity:1}}
.plane{animation:hover 3.4s ease-in-out infinite}
.eyes{transform-box:fill-box;transform-origin:center;animation:blink 5.1s infinite}
.wave{animation:wave 1.8s infinite}.w1{animation-delay:.2s}.w2{animation-delay:.4s}
.trail path{animation:run 1s linear infinite}
.holes path{animation:holes 1.6s linear infinite}
.flap{transform-origin:4px -2px;animation:clap 4s ease-in infinite}
.reel{transform-box:fill-box;transform-origin:center;animation:turn 5s linear infinite}
.done path{animation:done 8s linear infinite}
.scarf{transform-origin:24px 138px;animation:flap .7s ease-in-out infinite}
.flag{transform-origin:830px 0;animation:flag 2.2s ease-in-out infinite}
.pill{transform-box:fill-box;transform-origin:center;animation:pulse 1.6s ease-in-out infinite}
"""
OWN = {
    "rider": ".own{animation:bob 2.6s ease-in-out infinite}.plane{animation:none}",
    "pilot": ".own{animation:bob 2.6s ease-in-out infinite}",
    "loop": ".ring,.plane{transform-origin:68px 68px;animation:turn 7s linear infinite}",
    "play": ".plane{transform-box:fill-box;transform-origin:center;animation:pulse 1.8s ease-in-out infinite}",
    "clapper": ".plane{animation:none}",
    "seek": ".plane{animation:slide 8s linear infinite}@keyframes slide{0%{transform:translateX(-202px)}92%,100%{transform:translateX(120px)}}",
    "tow": ".plane{animation:none}",
    "cross": ".plane{animation:cross 6s ease-out infinite}",
    "kite": ".plane{animation:none}",
}


def banner(
    key, idea, scope="", colours="", width=1200, height=320, radius=36, foot=None
):
    """scope keeps the moves of many banners on one page apart, foot is the radius at the bottom."""
    foot = radius if foot is None else foot
    _, _, draw, view, *_ = idea
    x, y, wide, high = map(float, view.split())
    scale = min(960 / wide, 268 / high)
    move = f"translate({(width - wide * scale) / 2 - x * scale:.1f} {(height - high * scale) / 2 - y * scale:.1f}) scale({scale:.3f})"
    css = (MOVES + OWN.get(key, "")).replace("\n", "")
    if scope:
        css = (
            OWN.get(key, "")
            .replace("@keyframes", "\n@keyframes")
            .replace("}.", f"}}{scope} .")
            .replace(",.plane", f",{scope} .plane")
        )
        css = f"{scope} {css}" if css else ""
    css = (
        f"<style>@media (prefers-reduced-motion:no-preference){{{css}}}</style>"
        if css
        else ""
    )
    colours = f' style="{colours}"' if colours else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="tgrtmp"{colours}>'
        f'{css}<path fill="var(--ground)" d="M{radius} 0H{width - radius}a{radius} {radius} 0 0 1 {radius} {radius}V{height - foot}a{foot} {foot} 0 0 1-{foot} {foot}H{foot}a{foot} {foot} 0 0 1-{foot}-{foot}V{radius}a{radius} {radius} 0 0 1 {radius}-{radius}Z"/><g transform="{move}">{draw()}</g></svg>'
    )
