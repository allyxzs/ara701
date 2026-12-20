"""Regressão: run_id validado antes de virar caminho de arquivo.

Os endpoints de auditoria/relatório montavam RUNS/run_id/... sem validar
o identificador recebido na URL, permitindo travessia de caminho
(ex.: ../) para fora de data/runs/. valid_run_id é extraída via AST.
"""
import ast
import re
import unittest
from pathlib import Path

MAIN = Path(__file__).resolve().parents[1] / "app" / "main.py"
SOURCE = MAIN.read_text(encoding="utf-8")


def _load_valid_run_id():
    tree = ast.parse(SOURCE)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "valid_run_id"]
    assert len(nodes) == 1
    namespace = {"re": re}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(MAIN), "exec"), namespace)
    return namespace["valid_run_id"]


valid_run_id = _load_valid_run_id()


class ValidRunIdTests(unittest.TestCase):
    def test_accepts_generated_ids(self):
        self.assertTrue(valid_run_id("0123456789ab"))
        self.assertTrue(valid_run_id("deadbeefcafe"))

    def test_rejects_traversal_and_separators(self):
        for value in ("../segredo", "..%2f..", "a/b", "a\\b", "..", "."):
            self.assertFalse(valid_run_id(value), value)

    def test_rejects_wrong_length_and_charset(self):
        for value in ("", "abc", "0123456789abc", "0123456789AB", "zzzzzzzzzzzz"):
            self.assertFalse(valid_run_id(value), value)

    def test_both_report_endpoints_validate(self):
        self.assertEqual(SOURCE.count("if not valid_run_id(run_id)"), 2)


if __name__ == "__main__":
    unittest.main()
