"""Build the static research list and CV locally. No network access."""
import calendar
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from html import escape
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

OWNER = "Rodrigo Carril"
SECTIONS = {
    "publications": ("Publications", ("accepted", "published")),
    "working-papers": ("Working papers", ("working", "conditional")),
    "work-in-progress": ("Work in progress", ("in-progress",)),
    "other-writing": ("Other writing", ("other",)),
}
REQUIRED = {
    "in-progress": set(),
    "working": {"draft", "link"},
    "conditional": {"draft", "link", "journal", "decision"},
    "accepted": {"journal", "decision"},
    "published": {"journal", "published"},
    "other": {"journal", "published"},
}
FIELDS = {"id", "title", "authors", "state", "journal", "decision", "draft", "published",
          "volume", "issue", "article", "pages", "doi", "report", "publisher", "issn",
          "note", "link", "resources"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def has_private_path(text):
    text = text.replace("\\", "/")
    text = re.sub(r"""https?://[^\s{}"'<>\]]+""", "", text, flags=re.I)
    return re.search(r"file:/|~/|/(users|home|private|var/folders|tmp|volumes)/|\b[a-z]:[\\/]",
                     text, re.I)


def plain(value):
    require(isinstance(value, str) and value.strip() and
            not re.search(r"[<>\x00-\x1f]", value) and not has_private_path(value),
            "Expected nonempty public text without markup or local paths")


def check_url(target):
    require(isinstance(target, str) and not re.search(r"[<>\x00-\x1f]", target),
            "Expected a public URL")
    url = urlsplit(target)
    require(not re.search(r'[\s\\"]', target) and (
        (url.scheme == "https" and url.hostname and not url.username and not url.password)
        or re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*\.(pdf|txt)", target)),
        "Expected an HTTPS URL or a public download filename")


def unique_keys(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Duplicate JSON key")
    return obj


def validate(data):
    require(isinstance(data, dict) and set(data) == {"people", "papers"} and
            isinstance(data["people"], dict) and isinstance(data["papers"], list)
            and data["papers"], "Expected people and a nonempty papers list")
    for name, info in data["people"].items():
        plain(name)
        require(isinstance(info, dict) and set(info) <= {"url", "short"}, "Invalid person")
        if "url" in info:
            check_url(info["url"])
            require(info["url"].startswith("https://"), "Expected an author homepage")
        if "short" in info:
            plain(info["short"])

    seen = set()
    for p in data["papers"]:
        require(isinstance(p, dict) and {"id", "title", "authors", "state"} <= set(p)
                <= FIELDS, "Unexpected or missing paper fields")
        for key in p.keys() - {"authors", "resources", "link"}:
            plain(p[key])
        key, state = p["id"], p["state"]
        require(re.fullmatch("[a-z0-9-]+", key) and key not in seen, "Invalid or duplicate ID")
        seen.add(key)
        authors = p["authors"]
        require(isinstance(authors, list) and OWNER in authors, key + ": missing author")
        for author in authors:
            plain(author)
        require(len(set(authors)) == len(authors), key + ": duplicate author")
        require(state in REQUIRED and REQUIRED[state] <= p.keys(), key + ": incomplete state")
        for date in {"draft", "published", "decision"} & p.keys():
            require(re.fullmatch(r"[1-9]\d{3}-(0[1-9]|1[0-2])", p[date]),
                    key + ": expected YYYY-MM for " + date)
        require(("published" in p) == (state in ("published", "other")),
                key + ": publication date conflicts with state")
        require(not ("pages" in p and "article" in p), key + ": use pages or article")
        require("issue" not in p or "volume" in p, key + ": issue requires volume")
        if "doi" in p:
            require(re.fullmatch(r"10\.\d{4,9}/\S+", p["doi"]), key + ": invalid DOI")
        if "link" in p:
            check_url(p["link"])
        resources = p.get("resources", {})
        require(isinstance(resources, dict), key + ": expected resource labels and URLs")
        for label, url in resources.items():
            plain(label)
            check_url(url)
        if "doi" in p:
            for target in (p.get("link", ""), resources.get("Journal", "")):
                url = urlsplit(target)
                if url.hostname in ("doi.org", "dx.doi.org"):
                    require(unquote(url.path[1:]).casefold() == p["doi"].casefold(),
                            key + ": DOI and journal link disagree")


def parse_catalog(raw):
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
    validate(data)
    return data


def check_title_case(papers):
    # Flag likely slips for review without rewriting names or official titles.
    minor = set("a an the and as but or nor for at by from in into of on to under with".split())
    for paper in papers:
        if paper["state"] not in ("in-progress", "working", "conditional"):
            continue
        words = re.findall(r"[\w’']+", paper["title"])
        flagged = [word for i, word in enumerate(words) if word.islower()
                   and (word not in minor or i == 0 or i == len(words) - 1)]
        if flagged:
            print(f"Warning: check title case for {paper['id']} ({', '.join(flagged)})")


START = "<!-- BEGIN generated research -->"
END = "<!-- END generated research -->"
TEX = {x: "\\" + x for x in "&%$#_{}"}
TEX.update({"\\": r"\textbackslash{}", "~": r"\textasciitilde{}",
            "^": r"\textasciicircum{}", "’": "'"})


TEX_TRANSLATION = str.maketrans(TEX)


def tex(text):
    return text.translate(TEX_TRANSLATION)


def month(date):
    return calendar.month_name[int(date[5:])] + " " + date[:4]


def order(paper):
    state = paper["state"]
    if state == "accepted":
        return (True, paper["decision"])
    return (False, paper.get("published") or paper["draft"])


def groups(papers):
    for anchor, (name, states) in SECTIONS.items():
        items = [p for p in papers if p["state"] in states]
        if anchor != "work-in-progress":
            items.sort(key=lambda p: p["id"])
            items.sort(key=order, reverse=True)
        yield anchor, name, items


def join_names(names):
    if len(names) < 3:
        return " and ".join(names)
    return ", ".join(names[:-1]) + ", and " + names[-1]


def link(text, url):
    return f'<a href="{escape(url)}">{text}</a>' if url else text


def byline(p, people, web):
    names = []
    for name in p["authors"]:
        if name == OWNER:
            continue
        info = people.get(name, {})
        if web:
            names.append(link(escape(info.get("short", name)), info.get("url")))
        else:
            names.append(tex(name))
    return join_names(names)


def citation(p, web):
    state = p["state"]
    if state in ("working", "in-progress"):
        return ""
    fmt = escape if web else tex
    journal = fmt(p["journal"])
    if "report" in p and web:
        journal += " No. " + fmt(p["report"])
    venue = f"<cite>{journal}</cite>" if web else r"\emph{" + journal + "}"
    if state == "conditional":
        return "Conditionally accepted at the " + venue + ("." if web else ", " + month(p["decision"]))
    if state == "accepted":
        return "Forthcoming in " + venue
    if "report" in p and not web:
        venue += " No.~" + tex(p["report"])
    fields = [venue]
    if "volume" in p:
        prefix = "Volume " if not web and "issue" not in p else ""
        fields.append(prefix + fmt(p["volume"]) + (" (" + fmt(p["issue"]) + ")" if "issue" in p else ""))
    if web and "publisher" in p:
        fields.append(escape(p["publisher"]))
    fields.append(month(p["published"]))
    for field in ("pages", "article"):
        if field in p:
            fields.append(fmt(p[field]))
    if web and "issn" in p:
        fields[-1] += " (ISSN " + escape(p["issn"]) + ")"
    return ", ".join(fields)


def article(p, people):
    heading = link(escape(p["title"]), p.get("link"))
    lines = ["          <article>", f"            <h3>{heading}</h3>"]
    authors = byline(p, people, True)
    if authors:
        lines.append(f'            <p class="authors">With {authors}</p>')
    detail = citation(p, True)
    notes = []
    if p["state"] in ("conditional", "working"):
        notes.append((detail + " " if detail else "") + month(p["draft"]) + " draft.")
    elif detail:
        lines.append(f'            <p class="citation">{detail}</p>')
    if "note" in p:
        notes.append(escape(p["note"]))
    if notes:
        lines.append('            <p class="note">' + "<br>".join(notes) + "</p>")
    if p.get("resources"):
        lines.append('            <ul class="resources">')
        for label, url in p["resources"].items():
            lines.append("              <li>" + link(escape(label), url) + "</li>")
        lines.append("            </ul>")
    return lines + ["          </article>"]


def cv_item(p, people):
    title = p["title"]
    if p["id"] == "kiel":
        lower = {"for", "the", "of", "in"}
        title = " ".join(w if w in lower else w[:1].upper() + w[1:] for w in title.split())
    line = r"\item " + tex(title)
    authors = byline(p, people, False)
    if authors:
        line += (r" \\" if p["state"] == "in-progress" or p["id"] == "competition" else "")
        line += " (with " + authors + ")"
    detail = citation(p, False)
    if detail:
        line += "." + (r" \\ " if p["id"] == "voxdevlit" else " ") + detail + "."
    return line


def render(data):
    nav = ['      <nav aria-label="Research sections">']
    html = ['      <main id="research">']
    cv = ["% Generated from papers.json. Edit the catalog and rebuild."]
    for anchor, name, papers in groups(data["papers"]):
        if not papers:
            # Keep old bookmarks without breaking the section + section CSS rule.
            position = -2 if html[-1] == "" else len(html)
            html.insert(position, f'          <span id="{anchor}"></span>')
            continue
        nav.append(f'        <a href="#{anchor}">{name}</a>')
        html += [f'        <section id="{anchor}" aria-labelledby="{anchor}-title">',
                 f'          <h2 id="{anchor}-title">{name}</h2>']
        if anchor == "other-writing":
            cv.append(r"\CVBeforeOtherWriting")
        cv.append(r"\textbf{" + name.title().replace(" In ", " in ") + "}")
        if anchor in ("working-papers", "work-in-progress"):
            cv.append(r"\vspace{1mm}")
        cv.append(r"\begin{itemize}")
        for paper in papers:
            html.extend(article(paper, data["people"]))
            cv.append(cv_item(paper, data["people"]))
        html += ["        </section>", ""]
        cv += [r"\end{itemize}", "", r"\vspace{1mm}", ""]
    nav.append("      </nav>")
    return "\n".join(nav + html).rstrip(), "\n".join(cv[:-2])


def replace_region(page, content):
    require(page.count(START) == page.count(END) == 1 and page.index(START) < page.index(END),
            "Expected one ordered pair of research markers in index.html")
    return page.split(START)[0] + START + "\n" + content + "\n      " + END + page.split(END)[1]


ROOT = Path(__file__).resolve().parent
CV_DIR = Path(os.environ.get("CV_DIR", Path.home() / "Dropbox/UPF/CV")).expanduser().resolve()
PDF = "carrilCV.pdf"
SOURCES = ("carrilCV.tex", "resume.cls")


def git_bytes(root, *args):
    return subprocess.check_output(["git", *args], cwd=root)


def git(root, *args):
    return git_bytes(root, *args).decode().rstrip("\n")


def private_path(root, filename):
    return root / git(root, "rev-parse", "--git-path", filename)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    require(path.is_file() and not path.is_symlink(), "Missing or unsafe file: " + path.name)
    return path.read_bytes()


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.targets = set()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key == "id":
                require(value and value not in self.ids, "Missing or duplicate HTML id")
                self.ids.add(value)
            elif key in ("href", "src"):
                require(value, "Empty link")
                self.targets.add(value)


def public_files(root, html):
    page = Links()
    page.feed(html.decode("utf-8"))
    page.close()
    require(PDF in page.targets, "Missing CV link")
    files = {"index.html": html}
    entries = {}
    for target in page.targets:
        if target.startswith(("https://", "mailto:")):
            continue
        if target.startswith("#"):
            require(target[1:] in page.ids, "Broken anchor: " + target)
            continue
        if target == PDF:
            continue
        require(re.fullmatch(r"(?:assets/)?[A-Za-z0-9][A-Za-z0-9._-]*", target),
                "Unsafe local target: " + target)
        path = root
        for part in target.split("/"):
            if path not in entries:
                entries[path] = set(os.listdir(path))
            require(part in entries[path], "Missing or wrong case: " + target)
            path /= part
            require(not path.is_symlink(), "Symlink: " + target)
        data = read(path)
        require(data.strip(), "Empty file: " + target)
        if target.endswith(".pdf"):
            require(data.startswith(b"%PDF-") and b"%%EOF" in data[-1024:],
                    "Malformed PDF: " + target)
        if target.endswith(".txt"):
            text = data.decode("utf-8")
            require(not has_private_path(text) and not re.search(r"(?:^|,)\s*file\s*=", text, re.I | re.M),
                    "Check for local file references in " + target)
        files[target] = data
    return files


def check_pdf(path, extract=False):
    device = ["-sDEVICE=txtwrite", "-o", "-"] if extract else ["-sDEVICE=nullpage"]
    proc = subprocess.run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dPDFSTOPONERROR",
                           *device, "-f", str(path)], capture_output=True)
    require(proc.returncode == 0, "Cannot read PDF: " + path.name)
    return proc.stdout


def pdf_text(path):
    return check_pdf(path, extract=True).decode("utf-8", errors="replace")


def compile_cv(inputs, fragment, headings):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name, data in inputs.items():
            (work / name).write_bytes(data)
        (work / "research.tex").write_bytes(fragment)
        proc = subprocess.run(["latexmk", "-norc", "-pdf", "-interaction=nonstopmode",
                               "-halt-on-error", "-no-shell-escape", "carrilCV.tex"],
                              cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        output = proc.stdout.decode("utf-8", errors="replace")
        require(proc.returncode == 0, "CV compilation failed\n" + output[-1800:])
        log = (work / "carrilCV.log").read_text(errors="replace")
        require("Missing character:" not in log, "CV font is missing a character")
        text = "".join(pdf_text(work / PDF).lower().split())
        for heading in ["Research"] + headings:
            require(heading.lower().replace(" ", "") in text, "Missing CV section: " + heading)
        for line in log.splitlines():
            if line.startswith(("Overfull", "LaTeX Warning", "Output written on")):
                print(line)
        return read(work / PDF)


def replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.close()
            temp.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o644)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def install(outputs, originals):
    installed = []
    try:
        for path, data in outputs.items():
            if originals[path] == data:
                continue
            require(previous(path) == originals[path], "File changed during build: " + path.name)
            replace(path, data)
            installed.append(path)
    except BaseException:
        for path in reversed(installed):
            try:
                require(read(path) == outputs[path], "File changed during rollback")
                if originals[path] is None:
                    path.unlink()
                else:
                    replace(path, originals[path])
            except (OSError, ValueError):
                print("Restore manually and rebuild:", path, file=sys.stderr)
        raise


def previous(path):
    return read(path) if path.exists() or path.is_symlink() else None


def inputs(root, cv):
    require(root != cv and root not in cv.parents, "CV sources must stay outside the site")
    for folder in (cv, root):
        for path in folder.iterdir():
            if path.suffix in {".tex", ".cls", ".pdf", ".json", ".html", ".txt"}:
                require("conflict" not in path.name.lower() or "(" not in path.name,
                        "Resolve conflicted file: " + path.name)
    return {name: read(cv / name) for name in SOURCES}


def record(base, sources, fragment, public):
    return {"base": base,
            "private": {name: digest(data) for name, data in
                        {**sources, "research.tex": fragment}.items()},
            "public": {name: digest(data) for name, data in public.items()}}


def current_record(root, cv):
    files = public_files(root, read(root / "index.html"))
    files[PDF] = read(root / PDF)
    files["papers.json"] = read(root / "papers.json")
    require(files[PDF] == read(cv / PDF), "Local CVs differ")
    return record(git(root, "rev-parse", "HEAD"), inputs(root, cv), read(cv / "research.tex"), files)


def build(root, cv):
    receipt = private_path(root, "cv-review.json")
    receipt.unlink(missing_ok=True)
    base = git(root, "rev-parse", "HEAD")
    sources = inputs(root, cv)
    originals = {p: previous(p) for p in (cv / "research.tex", cv / PDF, root / PDF,
                                          root / "index.html")}
    require(originals[root / "index.html"] is not None, "Missing index.html")
    raw = read(root / "papers.json")
    data = parse_catalog(raw)
    check_title_case(data["papers"])
    content, tex_source = render(data)
    html = replace_region(originals[root / "index.html"].decode("utf-8"), content).encode("utf-8")
    fragment = tex_source.encode("utf-8")
    files = public_files(root, html)
    for name in files:
        if name.endswith(".pdf"):
            check_pdf(root / name)
    files["papers.json"] = raw
    headings = [name for _, name, papers in groups(data["papers"]) if papers]
    files[PDF] = compile_cv(sources, fragment, headings)
    expected = record(base, sources, fragment, files)
    require(inputs(root, cv) == sources and read(root / "papers.json") == raw,
            "Input changed during build. Rebuild before review.")
    install({cv / "research.tex": fragment, cv / PDF: files[PDF], root / PDF: files[PDF],
             root / "index.html": html}, originals)
    require(expected == current_record(root, cv), "Files changed during build. Rebuild.")
    payload = json.dumps(expected, sort_keys=True).encode()
    replace(receipt, payload)
    return digest(payload)


if __name__ == "__main__":
    try:
        token = build(ROOT, CV_DIR)
        print("Local build only. Review the PDFs, downloads and all unpublished changes.")
        print(git(ROOT, "status", "--short", "--untracked-files=all") or "Clean working tree")
        print("REVIEW=" + token)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
