"""Django-free sanity checks: python compiles, template blocks balance, {% url %} names resolve."""
import pathlib, re, py_compile, sys

root = pathlib.Path(__file__).resolve().parents[1]
errors = []

def project_files(pattern):
    ignored = {".venv", "venv", ".git", "staticfiles", "node_modules"}
    return (p for p in root.rglob(pattern) if not ignored.intersection(p.relative_to(root).parts))


for py in project_files("*.py"):
    try:
        py_compile.compile(str(py), doraise=True)
    except py_compile.PyCompileError as exc:
        errors.append(str(exc))

url_names = set()
for urls in list((root / "apps").glob("*/urls.py")):
    ns = re.search(r'app_name\s*=\s*"(\w+)"', urls.read_text()).group(1)
    for n in re.findall(r'name="(\w+)"', urls.read_text()):
        url_names.add(f"{ns}:{n}")
url_names |= {"media"}

openers = {"if": "endif", "for": "endfor", "block": "endblock", "with": "endwith"}
templates = list(project_files("*.html"))
for tpl in templates:
    text = tpl.read_text()
    stack = []
    for m in re.finditer(r"{%\s*(\w+)([^%]*)%}", text):
        tag = m.group(1)
        if tag in openers:
            stack.append(tag)
        elif tag in openers.values():
            if not stack or openers[stack[-1]] != tag:
                errors.append(f"{tpl.relative_to(root)}: unexpected {tag} (open: {stack})")
            else:
                stack.pop()
        elif tag in ("elif", "else", "empty"):
            pass
        elif tag == "url":
            name = re.match(r"\s*['\"]([\w:]+)['\"]", m.group(2))
            if name and name.group(1) not in url_names:
                errors.append(f"{tpl.relative_to(root)}: unknown url name {name.group(1)}")
    if stack:
        errors.append(f"{tpl.relative_to(root)}: unclosed {stack}")
    # {% extends %} targets and includes exist
    for t in re.findall(r"{%\s*(?:extends|include)\s+['\"]([^'\"]+)['\"]", text):
        if not any(p.as_posix().endswith(t) for p in templates):
            errors.append(f"{tpl.relative_to(root)}: missing template {t}")

print("\n".join(errors) if errors else "static checks OK")
sys.exit(1 if errors else 0)
