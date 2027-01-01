"""Write the API reference from the source of the library, which does not have to be installed.

A line such as `::: Player` in a page of the reference becomes the signature, the text and the parameters of that name.
"""

import ast
import html
import json
import re
from pathlib import Path

from properdocs.exceptions import PluginError
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer

PACKAGE = "tgrtmp"
SOURCE = Path(__file__).parents[2] / PACKAGE
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
DIRECTIVE = re.compile(r"^::: ([\w.]+)$", re.MULTILINE)
HEADING = re.compile(r"^#+ `([\w.]+)\(?.*?`", re.MULTILINE)
SECTION = re.compile(r"^(Args|Returns|Raises):$", re.MULTILINE)
ENTRY = re.compile(r"^(\*{0,2}[\w.]+)(?: \((.+?)\))?: (.*)$")

names = {}
pages = {}
entries = []


def slug(name):
    return name.lower().replace("_", "-").replace(".", "-")


def exports():
    tree = ast.parse((SOURCE / "__init__.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "__all__":
            return [
                name
                for name in ast.literal_eval(node.value)
                if not name.startswith("_")
            ]
    raise PluginError(f"{PACKAGE} has no __all__")


def on_pre_build(config):
    """Read the source again, it may have changed, and note the page of every name."""
    names.clear()
    pages.clear()
    entries.clear()
    for file in SOURCE.glob("*.py"):
        for node in ast.parse(file.read_text(encoding="utf-8")).body:
            if isinstance(node, (*FUNCTION, ast.ClassDef)):
                names[node.name] = node
    for file in Path(config.docs_dir, "reference").glob("*.md"):
        text = file.read_text(encoding="utf-8")
        for name in DIRECTIVE.findall(text):
            pages[name] = file.stem
            for member in members(find(name)):
                pages[f"{name}.{member.name}"] = file.stem
        if file.stem != "index":
            # The names of the native module are written by hand, below a heading of their own
            for name in HEADING.findall(text):
                pages[name] = file.stem
    missing = [name for name in exports() if name not in pages]
    if missing:
        raise PluginError(f"The reference does not mention {', '.join(missing)}")


def find(name):
    if name not in names:
        raise PluginError(f"The reference asks for an unknown name: {name}")
    return names[name]


def decorators(node):
    return [ast.unparse(item) for item in node.decorator_list]


def members(node):
    """The public methods and properties of a class, in the order of the source."""
    if not isinstance(node, ast.ClassDef):
        return []
    return [
        item
        for item in node.body
        if isinstance(item, FUNCTION)
        and not item.name.startswith("_")
        and ast.get_docstring(item)
        and not any(name.endswith(".setter") for name in decorators(item))
    ]


def prose(text):
    """Link the names of this library that a docstring mentions."""

    def replace(match):
        name = match[1].removesuffix("()").removeprefix(f"{PACKAGE}.")
        name = re.sub(r"^player\.", "Player.", name)
        return (
            f"[{match[0]}]({pages[name]}.md#{slug(name)})"
            if name in pages
            else match[0]
        )

    return re.sub(r"`([\w.]+(?:\(\))?)`", replace, text or "")


def inline(text):
    """Docstrings of parameters go into HTML, where Markdown does not run."""
    text = html.escape(" ".join((text or "").split()), quote=False)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", text)


def parse(node):
    """Split a docstring into its text and its sections."""
    parts = SECTION.split(ast.get_docstring(node) or "")
    found = {"text": parts[0].strip(), "Args": [], "Returns": "", "Raises": []}
    for title, body in zip(parts[1::2], parts[2::2], strict=True):
        lines = body.strip("\n").split("\n")
        if title == "Returns":
            found[title] = " ".join(line.strip() for line in lines if line.strip())
            continue
        for line in lines:
            entry = ENTRY.match(line.removeprefix("    "))
            if entry:
                found[title].append(list(entry.groups()))
            elif line.strip():
                if not found[title] or not line.startswith("        "):
                    raise PluginError(
                        f"The docstring of {node.name} is not understood: {line}"
                    )
                found[title][-1][2] += f" {line.strip()}"
    return found


def defaults(node):
    """Every parameter in order, with its default, or None when it has to be passed."""
    arguments = node.args
    normal = arguments.posonlyargs + arguments.args
    given = [None] * (len(normal) - len(arguments.defaults)) + arguments.defaults
    pairs = [
        *zip(normal, given, strict=True),
        *zip(arguments.kwonlyargs, arguments.kw_defaults, strict=True),
    ]
    return {
        item.arg: value and ast.unparse(value)
        for item, value in pairs
        if item.arg not in ("self", "cls")
    }


def signature(node, name):
    known = defaults(node)
    keywords = {item.arg for item in node.args.kwonlyargs}
    parts = []
    for parameter, default in known.items():
        if parameter in keywords and "*" not in parts:
            parts.append("*")
        parts.append(parameter if default is None else f"{parameter}={default}")
    if node.args.kwarg:
        parts.append(f"**{node.args.kwarg.arg}")
    one = f"{name}({', '.join(parts)})"
    if len(one) > 76:
        one = f"{name}(\n" + "".join(f"    {part},\n" for part in parts) + ")"
    code = highlight(one, PythonLexer(), HtmlFormatter(nowrap=True)).strip()
    return f'<div class="highlight"><pre><code>{code}</code></pre></div>'


def parameters(node, documented, prefix):
    known = defaults(node)
    described = [name for name, _, _ in documented if not name.startswith("*")]
    if sorted(described) != sorted(known):
        wrong = sorted(set(described) ^ set(known))
        raise PluginError(
            f"The docstring of {prefix} and its parameters differ: {', '.join(wrong)}"
        )
    out = []
    for name, kind, text in documented:
        default = known.get(name)
        default = (
            f"<i>default <code>{html.escape(default, quote=False)}</code></i>"
            if default
            else ""
        )
        kind = f" <span>{html.escape(kind, quote=False)}</span>" if kind else ""
        out.append(
            f'<div id="{slug(prefix + "." + name.lstrip("*"))}"><dt><b>{name}</b>{kind}{default}</dt>'
            f"<dd>{inline(text)}</dd></div>"
        )
    return f'<dl class="params">{"".join(out)}</dl>' if out else ""


def callable_parts(node, name):
    doc = parse(node)
    parts = [
        prose(doc["text"]),
        signature(node, name.split(".")[-1]),
        parameters(node, doc["Args"], name),
    ]
    if doc["Returns"]:
        parts.append(f"**Returns** {prose(doc['Returns'])}")
    if doc["Raises"]:
        parts.append(
            "**Raises**\n\n"
            + "\n".join(f"- `{kind}`: {prose(text)}" for kind, _, text in doc["Raises"])
        )
    return parts


def note(name, kind, text):
    summary = re.sub(r"[`*]", "", " ".join(text.split("\n\n")[0].split()))
    entries.append([name, kind, summary, f"reference/{pages[name]}/#{slug(name)}"])


def document(name, level):
    node = find(name)
    text = ast.get_docstring(node) or ""
    if isinstance(node, ast.ClassDef):
        note(name, "class", text)
        parts = [f"{'#' * level} `{name}` {{ #{slug(name)} }}", prose(text)]
        for member in members(node):
            full = f"{name}.{member.name}"
            heading = "#" * (level + 1)
            if "property" in decorators(member):
                note(full, "property", ast.get_docstring(member))
                parts += [
                    f"{heading} `{full}` {{ #{slug(full)} }}",
                    '<p class="kind">Property</p>',
                    prose(ast.get_docstring(member)),
                ]
            else:
                note(full, "method", ast.get_docstring(member))
                parts += [
                    f"{heading} `{full}()` {{ #{slug(full)} }}",
                    *callable_parts(member, full),
                ]
        return "\n\n".join(part for part in parts if part)
    note(name, "function", text)
    parts = [
        f"{'#' * level} `{name}()` {{ #{slug(name)} }}",
        *callable_parts(node, name),
    ]
    return "\n\n".join(part for part in parts if part)


def options():
    """What `publish` passes on to the player: the parameters of the player that it does not have itself."""
    player = next(
        item
        for item in find("Player").body
        if isinstance(item, FUNCTION) and item.name == "__init__"
    )
    own = {*defaults(find("publish")), "window_bytes"}
    documented = parse(player)["Args"]
    known = defaults(player)
    out = []
    for name, kind, text in documented:
        if name not in own:
            out.append(
                f'<div id="publish-{slug(name)}"><dt><b>{name}</b> <span>{html.escape(kind, quote=False)}</span>'
                f"<i>default <code>{html.escape(known[name], quote=False)}</code></i></dt><dd>{inline(text)}</dd></div>"
            )
    parameters(player, documented, "Player")  # Complains when the two differ
    return f'<dl class="params">{"".join(out)}</dl>'


def on_page_markdown(markdown, page, config, files):
    if not page.file.src_uri.startswith("reference/"):
        return markdown
    if page.file.name != "index":
        # What is written by hand goes into the search too
        for match in re.finditer(
            r"^#+ `([\w.]+)(\(\))?` \{ #[\w-]+ \}\n\n(.+)$", markdown, re.MULTILINE
        ):
            kind = "method" if "." in match[1] else "function"
            note(
                match[1],
                kind if match[2] else "property" if "." in match[1] else "class",
                match[3],
            )
    markdown = markdown.replace("<!-- reference:options -->", options())
    return DIRECTIVE.sub(lambda match: document(match[1], 2), markdown)


def on_post_build(config):
    folder = Path(config.site_dir, "search")
    folder.mkdir(exist_ok=True)
    folder.joinpath("reference.json").write_text(
        json.dumps(entries, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
