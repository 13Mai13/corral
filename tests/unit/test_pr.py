"""A PR's shape before its diff: changed lines by kind of file, and the files grouped the same way."""

from corral.pr import ChangedFile, kind_of, overview, totals


def test_each_file_gets_a_kind():
    kinds = {
        "src/checkout/cart.py": "source",
        "web/app/Cart.tsx": "source",
        "tests/test_cart.py": "tests",
        "web/app/Cart.test.tsx": "tests",
        "pkg/cart_test.go": "tests",
        "spec/cart_spec.rb": "tests",
        "uv.lock": "generated",
        "package-lock.json": "generated",
        "api/v1/cart_pb2.py": "generated",
        "web/__snapshots__/Cart.test.tsx.snap": "generated",
        "gen/openapi/client.ts": "generated",
        "CLAUDE.md": "agent notes",
        "web/AGENTS.md": "agent notes",
        ".claude/settings.json": "agent notes",
        "README.md": "docs",
        "docs/cart.md": "docs",
        ".github/workflows/ci.yml": "config",
        "pyproject.toml": "config",
        "Dockerfile": "config",
    }
    assert {path: kind_of(path) for path in kinds} == kinds


def test_totals_per_kind_most_attention_first():
    files = [
        ChangedFile("uv.lock", 900, 850),
        ChangedFile("src/cart.py", 40, 10),
        ChangedFile("tests/test_cart.py", 60, 0),
        ChangedFile("src/price.py", 5, 5),
        ChangedFile("CLAUDE.md", 3, 1),
    ]
    assert totals(files) == [
        ("source", 2, 45, 15),
        ("tests", 1, 60, 0),
        ("agent notes", 1, 3, 1),
        ("generated", 1, 900, 850),
    ]


def test_the_overview_shows_the_shape_then_the_files_by_kind():
    files = [
        ChangedFile("uv.lock", 900, 850),
        ChangedFile("src/cart.py", 40, 10),
        ChangedFile("tests/test_cart.py", 60, 0),
    ]
    text = overview("me/shop", "12", "Faster checkout", files)
    lines = text.splitlines()
    assert lines[0] == "me/shop#12  Faster checkout"
    assert "source         1 file     +40    -10" in text
    assert "tests          1 file     +60     -0" in text
    assert "generated      1 file    +900   -850" in text
    assert text.index("── source") < text.index("── tests") < text.index("── generated")
    assert "   +40   -10  src/cart.py" in text
