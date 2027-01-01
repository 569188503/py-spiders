# -*- coding: utf-8 -*-
import ast
import os
import py_compile

TESTER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(os.path.dirname(TESTER))
py_files = [
    os.path.join(TESTER, "scripts/test_runner.py"),
    os.path.join(TESTER, "scripts/base/spider.py"),
    os.path.join(TESTER, "examples/示例蜘蛛.py"),
    os.path.join(ROOT, "skills/movie-spider/assets/spider_skeleton.py"),
    os.path.join(ROOT, "skills/movie-spider/scripts/selftest_template.py"),
    os.path.join(ROOT, "skills/haikuo-miniapp/scripts/build_json.py"),
    os.path.join(ROOT, "skills/haikuo-miniapp/scripts/extract_rule.py"),
]
for path in py_files:
    py_compile.compile(path, doraise=True)
    ast.parse(open(path, encoding="utf-8").read(), feature_version=(3, 8))
    print("OK", os.path.relpath(path, ROOT))
docs = [
    "SKILL.md",
    "README.md",
    "requirements.txt",
    "skills/movie-spider/SKILL.md",
    "skills/movie-spider/references/api-contract.md",
    "skills/movie-spider/references/delivery-rules.md",
    "skills/spider-tester/SKILL.md",
    "skills/spider-tester/SHELL_COMPAT.md",
    "skills/spider-tester/references/verdict-mapping.md",
    "skills/spider-proxy/SKILL.md",
    "skills/cover-decrypt/SKILL.md",
    "skills/haikuo-miniapp/SKILL.md",
    "skills/haikuo-miniapp/skill.yaml",
    "skills/haikuo-miniapp/commands/海阔视界小程序.md",
    "skills/haikuo-miniapp/references/delivery-rules.md",
    "skills/haikuo-miniapp/scripts/selftest.js",
]
for rel in docs:
    assert os.path.isfile(os.path.join(ROOT, rel)), rel
    print("OK", rel)
print("selftest PASS")
