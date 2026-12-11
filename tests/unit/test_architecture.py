"""Enforces the modular-monolith rules: modules may only import each other's public layers."""
import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2] / "apps"

# module -> modules it is allowed to depend on (everything may use `core`)
ALLOWED = {
    "core": set(),
    "accounts": set(),
    "engines": set(),
    "detection": {"engines"},
    "alerts": {"accounts"},
    "modelops": {"engines"},
    "dashboard": {"detection", "alerts", "engines", "modelops"},
}
# the only parts of another module that may be imported
PUBLIC = {"services", "context", "models", "classifiers", "forms"}
PUBLIC_CROSS = {("detection", "engines"): {"services"}, ("alerts", "accounts"): {"services"},
                ("modelops", "engines"): {"services", "classifiers"}, ("dashboard", "detection"): {"services"},
                ("dashboard", "alerts"): {"services"}, ("dashboard", "engines"): {"services"}, ("dashboard", "modelops"): {"services"}}


def imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("apps."):
            parts = node.module.split(".")
            yield parts[1], (parts[2] if len(parts) > 2 else None), [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module == "apps":
            for a in node.names:
                yield a.name, None, []


class ArchitectureTests(unittest.TestCase):
    def test_dependency_direction_and_public_surface(self):
        problems = []
        for module_dir in ROOT.iterdir():
            if not module_dir.is_dir() or module_dir.name.startswith("_"):
                continue
            me = module_dir.name
            for py in module_dir.rglob("*.py"):
                if "migrations" in py.parts:
                    continue
                for target, sub, names in imports(py):
                    if target == me or target == "core":
                        continue
                    if target not in ALLOWED.get(me, set()):
                        problems.append(f"{py.relative_to(ROOT)} imports apps.{target} (not allowed for {me})")
                        continue
                    ok = PUBLIC_CROSS.get((me, target), set())
                    imported = {sub} if sub else set(names)
                    if not imported <= ok:
                        problems.append(f"{py.relative_to(ROOT)} imports {target}.{sorted(imported)} (public: {sorted(ok)})")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_pure_modules_do_not_import_django(self):
        pure = ["core/contracts.py", "core/imaging.py", "engines/face_detectors.py", "engines/classifiers.py",
                "engines/local_engine.py", "engines/external_engine.py", "modelops/dataset.py", "modelops/augment.py",
                "modelops/metrics.py", "modelops/evaluation.py", "modelops/training.py", "detection/annotate.py"]
        for rel in pure:
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("import django", src, rel)
            self.assertNotIn("from django", src, rel)


if __name__ == "__main__":
    unittest.main()
