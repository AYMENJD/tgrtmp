"""The colours to choose from. Each ground has its own set, and the names are explained in shapes.py."""


def palette(
    name, text, main, dark, deep, acc, accdeep, on_brand, on_light=None, on_dark=None
):
    same = {
        "acc": acc,
        "accdeep": accdeep,
        "white": "#fff",
        "sky": "#2aabee",
        "screen": dark,
        "glass": "#eaf6ff",
        "cap": "#7b4427",
        "capdeep": "#57301b",
        "strap": "#2a1710",
    }
    light = (
        same
        | {
            "ground": "#fff",
            "cut": "#fff",
            "ink": dark,
            "body": main,
            "face": dark,
            "deep": deep,
            "paper": dark,
            "shade": f"color-mix(in srgb,{dark} 72%,#fff)",
            "rail": f"color-mix(in srgb,{main} 25%,#fff)",
        }
        | (on_light or {})
    )
    night = (
        light
        | {
            "ground": dark,
            "cut": dark,
            "ink": "#fff",
            "paper": "#fff",
            "shade": f"color-mix(in srgb,{main} 35%,#fff)",
            "rail": f"color-mix(in srgb,{main} 30%,{dark})",
        }
        | (on_dark or {})
    )
    brand = (
        same
        | {
            "ground": main,
            "cut": main,
            "ink": dark,
            "body": "#fff",
            "face": dark,
            "deep": f"color-mix(in srgb,{main} 32%,#fff)",
            "paper": dark,
            "shade": f"color-mix(in srgb,{dark} 72%,#fff)",
            "rail": f"color-mix(in srgb,{main} 65%,#fff)",
        }
        | on_brand
    )
    for colours in (light, night, brand):
        colours["seam"] = "transparent"  # A gap that only the one-colour logo needs
    return {
        "name": name,
        "text": text,
        "light": light,
        "dark": night,
        "brand": brand,
        "swatch": (main, dark, acc),
    }


PALETTES = {
    "violet": palette(
        "Violet",
        "New in the family, and it stands out next to the blue of Telegram.",
        "#8b6cff",
        "#160f2e",
        "#5a3bd6",
        "#ffc93d",
        "#cf9200",
        {},
    ),
    "orange": palette(
        "Orange",
        "The colour of a sunset, and of the screws in a workshop. Warm and loud.",
        "#ff8a2b",
        "#2b1407",
        "#cf5a05",
        "#1f6bff",
        "#1147b8",
        {},
    ),
    "telegram": palette(
        "Telegram and live red",
        "The blue of Telegram with the red of a live badge. Closest to Pytdbot and tdjson.",
        "#2aabee",
        "#0a1a2a",
        "#1179b3",
        "#ff3b4e",
        "#bd1f31",
        {},
    ),
    "night": palette(
        "Night flight",
        "A dark sky with one bright plane. For channels that play all night.",
        "#18204a",
        "#0b1026",
        "#c98a00",
        "#ff5a4e",
        "#c03027",
        {
            "ink": "#fff",
            "body": "#ffc93d",
            "deep": "#c98a00",
            "paper": "#fff",
            "face": "#0b1026",
            "shade": "#b9c0e4",
            "rail": "#3a4480",
        },
        {"body": "#ffb400", "rail": "#ffe7ad"},
        {"body": "#ffc93d", "rail": "#4a4632"},
    ),
    "lime": palette(
        "Lime",
        "Like the vest of the people on a runway. No one will miss it.",
        "#b9ee3b",
        "#161d06",
        "#6f9a0c",
        "#ff4d6a",
        "#c0243f",
        {"body": "#2f7d1c", "deep": "#1d5a10", "face": "#f3ffd6"},
        {"body": "#86bf0c"},
        {"body": "#b9ee3b"},
    ),
    "airmail": palette(
        "Air mail",
        "Cream paper, blue ink and a red stamp, like a letter that came by plane.",
        "#2f63d8",
        "#14213d",
        "#1c419a",
        "#e5383b",
        "#a51f22",
        {
            "ground": "#fbeed5",
            "cut": "#fbeed5",
            "body": "#2f63d8",
            "deep": "#1c419a",
            "ink": "#14213d",
            "face": "#fff",
            "rail": "#dccfb6",
        },
        {"face": "#fff"},
        {"body": "#5b8cff", "deep": "#2f63d8"},
    ),
}


def style(colours):
    return ";".join(f"--{name}:{value}" for name, value in colours.items())
