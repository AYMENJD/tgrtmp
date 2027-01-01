"""The ideas for the logo. Each one draws the name, and the picture that stands alone as the icon."""

from shapes import X, at, dot, eyes, fill, folded, ghost, letter, line, plane, word

ROUND = ' stroke-linecap="round" stroke-linejoin="round"'
SLAB = "M0 136V{r}a{r} {r} 0 0 1 {r}-{r}H{w}a{r} {r} 0 0 1 {r} {r}V136H168V127a25 25 0 0 0-50 0V136H84V127a25 25 0 0 0-50 0V136Z"


def slab(radius, colour="body"):
    """The m as one solid piece with two doorways."""
    return fill(SLAB.format(r=radius, w=202 - radius), colour)


def trail(d, colour="ink", width=9, dash="1 20"):
    return f'<g class="trail">{line(d, width, colour, ROUND + f""" stroke-dasharray="{dash}" """)}</g>'


# 1 The p is a play button
def play_mark():
    return fill("M0 68A68 68 0 1 1 68 136C46 136 35 145 34 166V204H0Z", "body") + plane(
        72, 68, 92, "face", 36
    )


# 2 Loop
def loop_mark():
    return (
        line("M17 0V204", 34, "ink")
        + f'<g class="ring">{line("M117.3 81.2A51 51 0 1 1 74 17.4", 34, "body")}</g>'
        + plane(112, 26, 96, "ink", 52, 7)
    )


def loop_icon():
    return (
        line("M136 86A70 70 0 1 1 84 0.5", 36, "body")
        + plane(127, 10, 122, "paper", 52, 9)
        + at(-4, 0, eyes(52, 60, 42, "ink"))
    )


# 3 The pilot
def pilot_mark():
    cap = fill(
        "M-7 88V62C-7 18 26 -9 68 -9S143 18 143 62V88C143 100 124 100 123 86L122 46Q68 28 14 46L13 86C12 100-7 100-7 88Z",
        "cap",
    ) + line("M14 46Q68 28 122 46", 7, "capdeep")
    glass = line("M-4 63H140", 13, "strap") + "".join(
        f'<circle cx="{x}" cy="66" r="25" fill="var(--glass)" stroke="var(--acc)" stroke-width="10"/>'
        for x in (43, 97)
    )
    return (
        fill("M0 68A68 68 0 1 1 68 136C46 136 35 145 34 166V204H0Z", "body")
        + cap
        + glass
        + at(-2, 0, eyes(47, 56, 50))
        + plane(70, 12, 46, "white", 0, 0, "badge")
    )


# 4 The rider
def rider_mark(wind=True):
    scarf = f'<g class="scarf">{fill("M22 128C-14 116-34 142-70 124C-60 148-34 160-6 152L30 154Z", "acc", 4)}</g>'
    return (
        (scarf if wind else "")
        + at(0, 0, ghost((9, -5)), name="who")
        + ("" if wind else fill("M12 134L34 140L26 176L4 168Z", "acc", 5))
        + line("M22 137Q50 156 98 128", 20, "acc", ROUND)
        + (
            folded(76, 186, 196, "paper", "shade", 8)
            if wind
            else folded(92, 194, 172, "paper", "shade", 10)
        )
    )


# 5 The TV
def tv_mark():
    return (
        line("M88 6L52 -48M114 6L158 -56", 12, "ink", ROUND)
        + dot(52, -48, 11, "ink")
        + slab(40)
        + '<rect x="20" y="19" width="162" height="70" rx="24" fill="var(--screen)"/>'
        + at(0, 0, eyes(81, 45, 40, "white"))
    )


# 6 The clapper
def clapper_mark():
    def stripes(y):
        return "".join(
            fill(f"M{x} {y}h22l-14 26h-22z", "white") for x in (28, 76, 124, 172)
        )

    stick = '<clipPath id="stick"><rect x="0" y="0" width="202" height="26" rx="7"/></clipPath>'
    bar = f'<rect width="202" height="26" rx="7" fill="var(--screen)"/><g clip-path="url(#stick)">{stripes(0)}</g>'
    return (
        fill(
            "M0 136V26H202V136H168V130a25 18 0 0 0-50 0V136H84V130a25 18 0 0 0-50 0V136Z",
            "body",
        )
        + stick
        + at(0, 4, bar)
        + f'<g class="flap">{at(2, 0, at(0, -28, bar), -15)}</g>'
        + plane(101, 71, 74, "face")
    )


# 7 The film camera
def camera_mark():
    def reel(x, y, r):
        holes = "".join(
            dot(x + dx * r, y + dy * r, r * 0.2, "cut")
            for dx, dy in ((0, -0.5), (0.43, 0.25), (-0.43, 0.25))
        )
        return f'<g class="reel">{dot(x, y, r, "body")}{holes}</g>'

    return reel(50, -34, 40) + reel(136, -26, 32) + slab(26) + eyes(80, 48, 42)


# 8 The film plane
def film_plane(x, y, width, light="body", dark="deep", turn=0):
    holes = "".join(
        f'<rect x="{-7 + 23 * i}" y="0" width="12" height="9" rx="2.5" fill="var(--cut)" transform="translate(-72 -2) rotate(-18.3)"/>'
        for i in range(6)
    ) + "".join(
        f'<rect x="{20 * i}" y="0" width="11" height="8.5" rx="2.5" fill="var(--cut)" transform="translate(56 60) rotate(-73)"/>'
        for i in range(5)
    )
    return folded(x, y, width, light, dark, turn, over=holes)


def film_m():
    d = "M20 136V64a40.5 45 0 0 1 81 0V136M101 64a40.5 45 0 0 1 81 0V136"
    return (
        line(d, 40, "body")
        + f'<g class="holes">{line(d, 31, "cut", """ stroke-dasharray="8 9" """)}</g>'
        + line(d, 19, "body")
    )


# 9 The seek bar
def seek_bar(left, right, y, part, size, width):
    stop = left + (right - left) * part
    return (
        line(f"M{left} {y}H{right}", width, "rail", ROUND)
        + f'<g class="done">{line(f"M{left} {y}H{right}", width, "body", ROUND + f""" pathLength="100" stroke-dasharray="{100 * part:g} 200" """)}</g>'
        + plane(stop + size * 0.1, y - size * 0.05, size, "body", 38, 7)
    )


# 10 The pipe
def pipe_mark():
    def flange(x, y, width, height):
        return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="8" fill="var(--body)"/>'

    return (
        line("M19 4v124M19 90a46 46 0 0 1 46-46H78", 40, "body")
        + line("M42 30V66M44 104V74", 0, "deep")
        + fill("M0 12H38V22H0ZM0 102H38V112H0ZM60 24H70V64H60Z", "deep")
        + flange(-12, -14, 62, 28)
        + flange(-12, 110, 62, 26)
        + flange(68, 14, 26, 60)
    )


# Eyes on paper
def little_plane(x, y, width, light="body", dark="deep", turn=0):
    """A paper plane with the eyes of the family."""
    face = (
        fill("M96 -62L-30 28L-24 82L8 46Z", dark, 8)
        + fill("M-40 28L-38 43L-9 54L0 66L18 50Z", "seam")
        + fill("M96 -62L-104 0L-30 30L-4 40L58 80Z", light, 10)
        + at(36, -3, eyes(-12.8, 0, 25.6), 0, 1.25)
    )
    return at(x, y, face, turn, width / 200, "plane")


# The mast
def mast(colour="acc"):
    arcs = "".join(
        f'<g class="wave w{i}">{line(f"M{31 - r * 0.77:.1f} {-46 - r * 0.64:.1f}A{r} {r} 0 0 0 {31 - r * 0.77:.1f} {-46 + r * 0.64:.1f}M{31 + r * 0.77:.1f} {-46 - r * 0.64:.1f}A{r} {r} 0 0 1 {31 + r * 0.77:.1f} {-46 + r * 0.64:.1f}", 11, colour, ROUND)}</g>'
        for i, r in enumerate((32, 56))
    )
    return letter("t", "body") + dot(31, -46, 17, "body") + arcs


# 11 Signal
def waves(colour="acc", width=14):
    return "".join(
        f'<g class="wave w{i}">{line(f"M{-r * 0.5:g} {-r * 0.866:.1f}A{r} {r} 0 0 0 {-r * 0.5:g} {r * 0.866:.1f}", width, colour, ROUND)}</g>'
        for i, r in enumerate((30, 58, 86))
    )


# 12 Folded from paper
def fold_mark():
    return (
        fill("M4 8L30 30V200H4Z", "deep", 8)
        + fill("M30 70L150 70L30 134Z", "deep", 8)
        + fill("M4 4L152 68L30 70Z", "body", 8)
    )


# 13 Take off
def takeoff_mark():
    holes = "".join(
        f"M{x} 24L{x + 29} 137H{x + 28}L{x} 112L{x - 28} 137H{x - 29}Z"
        for x in (59, 143)
    )
    return f'<path fill="var(--body)" fill-rule="evenodd" d="M0 136V52a52 52 0 0 1 52-52H150a52 52 0 0 1 52 52V136Z{holes}"/>'


# 14 The kite
def kite(x, y, width, turn=0, flip=False):
    if not flip:
        return folded(x, y, width, "acc", "accdeep", turn)
    return f'<g transform="translate({x} {y}) scale(-1 1)">{folded(0, 0, width, "acc", "accdeep", turn)}</g>'


# 15 The banner that a plane tows
FLAG = "M-74 -66C40 -92 120 -40 240 -58S470 -92 590 -62S760 -52 830 -70V214C740 236 690 196 590 210S360 248 240 218S40 196 -74 220L-34 78Z"


# 16 Live
def live_pill(x, y, scale=1):
    text = line(
        "M0 0V30H15M28 0V30M40 0L51 30L62 0M90 0H74V30H90M74 15H87", 7.5, "white", ROUND
    )
    return at(
        x,
        y,
        '<rect width="176" height="58" rx="29" fill="var(--acc)"/>'
        + plane(36, 29, 38, "white", 0)
        + at(66, 14, text),
        0,
        scale,
        "pill",
    )


# 17 The crossbar
def cross_mark():
    return line("M31 -44V86a33 33 0 0 0 33 33H78", 34, "ink") + at(
        0,
        0,
        '<g><path fill="var(--body)" stroke="var(--cut)" stroke-width="20" paint-order="stroke" stroke-linejoin="round" '
        'd="M112 -16L-40 14L4 28L20 58L38 34L78 46Z"/></g>'
        + fill("M112 -16L4 28L20 58L38 34Z", "deep", 3)
        + fill("M112 -16L-40 14L4 28Z", "body", 6)
        + fill("M112 -16L36 34L78 46Z", "body", 6),
        name="plane",
    )


def put(name, body):
    return f'<g class="l l{list(X).index(name)} own">{at(X[name], 0, body)}</g>'


# The window of a plane
def window(x, y, width, height, border, frame="ink", size=1.0):
    r = width / 2 - 2
    return (
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{r}" fill="var(--sky)" stroke="var(--{frame})" stroke-width="{border}"/>'
        + plane(x + width / 2, y + height * 0.46, width * 0.74 * size, "white", 0)
    )


# The viewfinder
def corners(x, y, width, height, arm, stroke):
    right, low = x + width, y + height
    return line(
        f"M{x} {y + arm}V{y}H{x + arm}M{right - arm} {y}H{right}V{y + arm}M{right} {low - arm}V{low}H{right - arm}M{x + arm} {low}H{x}V{low - arm}",
        stroke,
        "body",
        ROUND,
    )


# The cloud
CLOUD = "M34 136a34 34 0 0 1-6-67a40 40 0 0 1 52-46a46 46 0 0 1 78 20a47 47 0 0 1 14 93H168V127a25 25 0 0 0-50 0V136H84V127a25 25 0 0 0-50 0V136Z"


# name: (title, text, what the name looks like, its view, the icon, its view)
IDEAS = {
    "pilot": (
        "The pilot",
        "The p is the ghost of Pytdbot, and here it has a job: it wears a leather cap, goggles and the Telegram plane as its badge, and it flies your stream to Telegram. A character that can carry the docs, the 404 page and stickers.",
        lambda: word("p") + put("p", pilot_mark()),
        "-10 -58 802 276",
        pilot_mark,
        "-16 -20 170 236",
    ),
    "rider": (
        "The rider",
        "The ghost stands on a paper plane, with a scarf in the wind. The most lively one, and the plane is big enough to be seen in the icon.",
        lambda: word("p") + put("p", at(6, -26, rider_mark(False))),
        "-10 -58 836 306",
        rider_mark,
        "-72 -14 260 280",
    ),
    "play": (
        "The play button",
        "The plane of Telegram, turned until it is a play button. It says video and Telegram in one shape, stays calm, and works at 16 pixels.",
        lambda: word("p") + put("p", play_mark()),
        "-10 -58 796 272",
        play_mark,
        "-10 -10 156 224",
    ),
    "loop": (
        "The loop",
        "For channels that play day and night: the bowl of the p is a circle that starts over, and the plane is its arrow. The icon is a repeat sign with a plane as its arrow.",
        lambda: word("p") + put("p", loop_mark()),
        "-10 -58 806 272",
        loop_icon,
        "-26 -48 224 228",
    ),
    "tv": (
        "The TV",
        "The m is a small television on three legs, and it looks back at you. The plane has just left its antenna.",
        lambda: word("m") + put("m", tv_mark()) + plane(652, -58, 72, "body", 6),
        "-10 -106 796 320",
        lambda: tv_mark() + plane(186, -84, 76, "paper", 0),
        "-14 -124 250 268",
    ),
    "camera": (
        "The film camera",
        "The m is an old film camera with two reels, and what comes out of its lens is a paper plane.",
        lambda: word("m") + put("m", camera_mark()) + plane(690, -54, 84, "body", 14),
        "-10 -92 800 306",
        lambda: (
            fill("M196 44L238 22V94L196 72Z", "deep", 10)
            + camera_mark()
            + plane(300, 52, 96, "paper", 38)
        ),
        "-10 -92 366 246",
    ),
    "clapper": (
        "The clapper",
        "Lights, camera, plane. The m is the clapper of a film set, and in the banner it claps before the stream starts.",
        lambda: word("m") + put("m", clapper_mark()),
        "-10 -98 796 312",
        clapper_mark,
        "-12 -92 226 240",
    ),
    "film": (
        "The film plane",
        "A strip of film, folded into a paper plane. The m is made from the same strip. This is what tgrtmp does, in one picture.",
        lambda: word("m") + put("m", film_m()) + film_plane(712, -62, 124),
        "-10 -122 806 336",
        lambda: film_plane(0, 0, 200, "body", "deep"),
        "-114 -86 228 190",
    ),
    "fold": (
        "Folded from paper",
        "One strip of paper, folded into a p that is also a plane and a play button. The most graphic one: no character, only a shape.",
        lambda: word("p") + put("p", fold_mark()),
        "-10 -58 816 272",
        fold_mark,
        "-18 -14 190 232",
    ),
    "cross": (
        "The crossbar",
        "A plane flies through the first t and becomes its crossbar. Small, quiet, and every letter stays easy to read.",
        lambda: (
            word("t", g=34, r=34, t2=34, m=34, p=34)
            + f'<g class="l l0 own">{at(0, 0, cross_mark())}</g>'
        ),
        "-54 -58 874 272",
        cross_mark,
        "-62 -62 194 212",
    ),
    "takeoff": (
        "Take off",
        "Look at the doorways of the m: they are two planes that fly up. Nothing is added to the name, and it works in one colour.",
        lambda: word("m") + put("m", takeoff_mark()),
        "-10 -58 796 272",
        takeoff_mark,
        "-12 -10 226 156",
    ),
    "seek": (
        "The seek bar",
        "The space between the g and the p is just right for the bar of a video player. The plane is its handle.",
        lambda: word() + seek_bar(244, 618, 180, 0.62, 74, 15),
        "-10 -58 796 276",
        lambda: (
            folded(0, -26, 168, "body", "deep") + seek_bar(-88, 88, 84, 0.62, 58, 17)
        ),
        "-108 -100 216 222",
    ),
    "signal": (
        "On the air",
        "The plane sends waves like a radio tower.",
        lambda: (
            word()
            + at(668, -58, waves("acc", 11), -8, 0.62)
            + plane(712, -64, 88, "body", 0)
        ),
        "-10 -118 796 332",
        lambda: at(18, 58, waves("acc", 17), -42, 1) + plane(74, 8, 146, "body", 0),
        "-86 -78 256 256",
    ),
    "pipe": (
        "The pipe",
        "A stream goes through a pipe. The r is that pipe, and planes shoot out of it.",
        lambda: (
            word("r", t2=12, m=12, p=12)
            + put("r", pipe_mark())
            + trail("M258 -36V-52", "ink", 9)
            + plane(272, -96, 82, "body", -12)
        ),
        "-10 -146 808 360",
        lambda: pipe_mark() + plane(26, -84, 128, "paper", -8),
        "-52 -146 176 292",
    ),
    "tow": (
        "The banner",
        "The planes above a beach, that pull a banner behind them. Here the banner is the name.",
        lambda: (
            f'<g class="flag">{fill(FLAG, "body", 10)}{word().replace("var(--ink)", "var(--face)")}</g>'
            + line("M832 -66L914 8M832 210L914 8", 7, "ink", ROUND)
            + plane(984, -10, 170, "ink", 38)
        ),
        "-92 -104 1176 346",
        lambda: (
            f'<g class="flag">{fill("M-92 -6C-60 -26-30 14 6 -8V74C-30 96-60 56-92 76L-76 35Z", "body", 8)}{at(-92, -24, eyes(36, 50, 32))}</g>'
            + line("M8 -4L62 6M8 72L62 6", 7, "ink", ROUND)
            + plane(96, -2, 108, "paper", 30)
        ),
        "-108 -66 268 200",
    ),
    "live": (
        "The live badge",
        "A picture with a ring and a LIVE badge below it. It says live in plain letters, but they are too small to read in small sizes.",
        lambda: word("p") + put("p", ghost()) + live_pill(596, -76, 1.0),
        "-10 -94 796 308",
        lambda: (
            '<circle cx="68" cy="68" r="100" fill="none" stroke="var(--acc)" stroke-width="12"/>'
            + at(68, 74, at(-68, -86, ghost()), 0, 0.8)
            + live_pill(-24, 138, 1.05)
        ),
        "-46 -46 228 252",
    ),
    "kite": (
        "The kite",
        "The ghost lets the plane fly on a string, so the connection never breaks. The friendliest one, but the string is thin in small sizes.",
        lambda: (
            word("p")
            + line("M652 42C640 -20 600 10 570 -40", 7, "ink", ROUND)
            + put("p", ghost((-13, -9)))
            + kite(548, -72, 128, 4, True)
        ),
        "-10 -136 796 350",
        lambda: (
            line("M118 110C176 96 150 40 168 -6", 7, "ink", ROUND)
            + ghost((10, -9))
            + kite(164, -42, 124)
        ),
        "-14 -98 250 316",
    ),
    "eyes": (
        "The little plane",
        "The paper plane is the character: it has the eyes of the ghost, so everybody sees that it belongs to Pytdbot, aioasr and aiomt. The icon is one shape that says Telegram, video that is on its way, and family.",
        lambda: word() + little_plane(683, -103, 184),
        "-10 -178 796 404",
        lambda: little_plane(0, 0, 200),
        "-112 -71 224 162",
    ),
    "mast": (
        "The mast",
        "The first t is a radio mast that sends in every direction. The plane is what it sends.",
        lambda: (
            word("t", g=20, r=20, t2=20, m=20, p=20)
            + put("t", mast())
            + plane(196, -66, 92, "body", 4)
        ),
        "-44 -108 840 322",
        lambda: mast() + plane(116, 8, 82, "paper", 0),
        "-36 -112 204 260",
    ),
    "window": (
        "The window seat",
        "The round part of the g is the window of a plane, and outside another plane flies by.",
        lambda: (
            word("g")
            + put(
                "g",
                line("M119 0V144a43 43 0 0 1-43 43H22", 34)
                + dot(68, 68, 68)
                + dot(68, 68, 46, "sky")
                + plane(66, 66, 66, "white"),
            )
        ),
        "-10 -58 796 272",
        lambda: (
            '<rect x="-14" y="-34" width="164" height="220" rx="76" fill="var(--body)"/>'
            + window(10, -8, 116, 168, 0)
            + at(68, 128, eyes(-20, 0, 40, "white"))
        ),
        "-40 -44 216 240",
    ),
    "finder": (
        "The viewfinder",
        "What you see through a camera: four corners, a red dot, and the plane in the middle of the picture.",
        lambda: (
            corners(-62, -104, 878, 366, 62, 14)
            + word()
            + f'<g class="wave">{dot(-14, -66, 14, "acc")}</g>'
            + plane(738, -48, 88, "body", 0)
        ),
        "-76 -118 906 394",
        lambda: (
            corners(-100, -100, 200, 200, 48, 18)
            + folded(0, 6, 136, "body", "deep")
            + f'<g class="wave">{dot(-66, -66, 13, "acc")}</g>'
        ),
        "-114 -114 228 228",
    ),
    "cloud": (
        "Above the clouds",
        "The m is a cloud, and the plane has just come out of it. Soft and friendly.",
        lambda: (
            word("m", p=12)
            + put("m", fill(CLOUD, "body") + eyes(81, 66, 40))
            + folded(560, -68, 112, "paper", "shade", 0)
        ),
        "-10 -118 808 332",
        lambda: (
            folded(140, -34, 138, "paper", "shade", 0)
            + fill(CLOUD, "body")
            + eyes(81, 66, 40)
        ),
        "-14 -88 246 234",
    ),
    "stunt": (
        "The stunt pilot",
        "The plane draws a loop above the name. In the banner the line behind it moves, like a stream that never stops.",
        lambda: (
            word()
            + trail(
                "M30 -78C160 -78 300 -44 392 -72C470 -96 460 -164 412 -160C366 -156 380 -84 470 -74C540 -66 600 -76 640 -84",
                "body",
                11,
                "1 21",
            )
            + plane(706, -92, 104, "body", 22)
        ),
        "-10 -176 796 390",
        lambda: (
            line(
                "M-92 74C-20 84 62 62 44 6C30 -36-32 -26-26 18C-20 58 32 52 62 14",
                17,
                "ink",
                ROUND,
            )
            + plane(92, -34, 118, "body", 2)
        ),
        "-112 -100 272 206",
    ),
}
