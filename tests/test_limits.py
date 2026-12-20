"""Limites e consentimento do ARA 701, sem rede e sem subir a API.

valid_http_url é extraída via AST do app/main.py para não importar
FastAPI/Playwright nos testes.
"""
import ast
import unittest
from pathlib import Path
from urllib.parse import urlparse

MAIN = Path(__file__).resolve().parents[1] / "app" / "main.py"
SOURCE = MAIN.read_text(encoding="utf-8")


def _load_valid_http_url():
    tree = ast.parse(SOURCE)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "valid_http_url"]
    assert len(nodes) == 1
    namespace = {"urlparse": urlparse}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(MAIN), "exec"), namespace)
    return namespace["valid_http_url"]


valid_http_url = _load_valid_http_url()


class ValidHttpUrlTests(unittest.TestCase):
    def test_accepts_http_and_https(self):
        self.assertTrue(valid_http_url("https://example.com/app"))
        self.assertTrue(valid_http_url("http://127.0.0.1:8000"))

    def test_rejects_other_schemes_and_bare_hosts(self):
        for value in ("file:///etc/passwd", "ftp://example.com", "example.com", "javascript:alert(1)"):
            self.assertFalse(valid_http_url(value), value)


class RequestLimitTests(unittest.TestCase):
    def test_audit_request_limits_declared(self):
        self.assertIn("pattern='^(url|repo)$'", SOURCE)
        self.assertIn("min_length=6, max_length=2048", SOURCE)   # target
        self.assertIn("default=6, ge=1, le=10", SOURCE)          # max_pages

    def test_repo_execution_requires_explicit_consent(self):
        self.assertIn("allow_repo_execution: bool = False", SOURCE)
        self.assertIn("Confirme que confia no repositório", SOURCE)

    def test_issue_creation_requires_explicit_repo(self):
        self.assertIn("create_issue: bool = False", SOURCE)
        self.assertIn("Informe o repositório GitHub para a issue", SOURCE)

    def test_github_token_comes_from_environment_only(self):
        self.assertIn("os.environ.get('GITHUB_TOKEN','')", SOURCE)
        self.assertIn(r"re.fullmatch(r'[\w.-]+/[\w.-]+',repo)", SOURCE)


class ExecutionGuardTests(unittest.TestCase):
    def test_subprocesses_have_timeouts(self):
        for timeout in ("timeout=120", "timeout=600", "timeout=300", "timeout=45", "timeout=20"):
            self.assertIn(timeout, SOURCE)

    def test_cloned_repo_is_shallow_and_cleaned_up(self):
        self.assertIn("'git','clone','--depth','1'", SOURCE)
        self.assertIn("shutil.rmtree(work,ignore_errors=True)", SOURCE)

    def test_local_server_binds_loopback_only(self):
        self.assertIn("'--host','127.0.0.1'", SOURCE)
        self.assertIn("'--bind','127.0.0.1'", SOURCE)


if __name__ == "__main__":
    unittest.main()
