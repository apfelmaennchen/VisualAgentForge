#!/usr/bin/env python3
import argparse
import ast
import fnmatch
import io
import json
import subprocess
import sys
from pathlib import Path

try:
    from tokenizers import Tokenizer

    TOKENIZERS_AVAILABLE = True
except ImportError:
    TOKENIZERS_AVAILABLE = False

DEFAULT_IGNORES = [
    ".git", ".venv", "venv", "__pycache__", "*.pyc",
    "build", "dist", "*.egg-info", ".pytest_cache", ".mypy_cache"
]

METADATA_FILES = [
    "pyproject.toml",
    "requirements.txt",
    "setup.py",
    "setup.cfg",
    "Pipfile",
]

# Mapping of common Ollama model names to Hugging Face Tokenizer repositories
MODEL_TOKENIZER_MAP = {
    "gemma4:12b": "hf-internal-testing/llama-tokenizer",
    "gemma4:31b": "alpindale/gemma-2b",
    "gemma": "alpindale/gemma-2b",
    "qwen3.5:9b": "Qwen/Qwen2.5-7B",
    "qwen3.6:35b": "Qwen/Qwen2.5-32B",
    "qwen": "Qwen/Qwen2.5-7B"
}


def load_gitignore(root: Path) -> list[str]:
    """Loads ignore patterns from .gitignore alongside standard defaults."""
    gitignore = root / ".gitignore"
    patterns = list(DEFAULT_IGNORES)
    if gitignore.exists():
        with open(gitignore, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    patterns.append(line.rstrip("/"))
    return patterns


def is_ignored(path: Path, root: Path, ignore_patterns: list[str]) -> bool:
    """Checks whether a given file or directory matches any ignore pattern."""
    rel_path = path.relative_to(root)
    for part in rel_path.parts:
        for pattern in ignore_patterns:
            if fnmatch.fnmatch(part, pattern) or fnmatch.fnmatch(str(rel_path), pattern):
                return True
    return False


def generate_tree(root: Path, ignore_patterns: list[str], prefix: str = "") -> str:
    """Generates an ASCII file tree representation for the prompt context."""
    output = []
    items = sorted([p for p in root.iterdir() if not is_ignored(p, root.parent, ignore_patterns)])
    for i, item in enumerate(items):
        is_last = (i == len(items) - 1)
        connector = "└── " if is_last else "├── "
        output.append(f"{prefix}{connector}{item.name}")
        if item.is_dir():
            extension = "    " if is_last else "│   "
            output.append(generate_tree(item, ignore_patterns, prefix + extension))
    return "\n".join(filter(None, output))


def extract_skeleton(filepath: Path, absolute_path: Path, include_docs: bool = False) -> str:
    """Parses Python source code and extracts classes, functions, and signature skeletons."""
    try:
        content = absolute_path.read_text(encoding="utf-8")
        node = ast.parse(content, filename=str(absolute_path))
    except Exception as e:
        return f'  <!-- Error parsing {filepath}: {e} -->\n'

    lines = []
    docstring = ast.get_docstring(node)
    if docstring:
        first_line = docstring.strip().split("\n")[0]
        lines.append(f'  """ {first_line} """')

    for item in node.body:
        if isinstance(item, (ast.Import, ast.ImportFrom)):
            lines.append(f"  {ast.unparse(item)}")

        elif isinstance(item, ast.ClassDef):
            lines.append(f"\n  class {item.name}:")
            class_doc = ast.get_docstring(item)
            if class_doc:
                if include_docs:
                    formatted_doc = "\n".join(f"      {line}" for line in class_doc.strip().split("\n"))
                    lines.append(f'      """\n{formatted_doc}\n      """')
                else:
                    lines.append(f'      """ {class_doc.strip().split("\n")[0]} """')

            for child in item.body:
                if isinstance(child, ast.FunctionDef):
                    args = ast.unparse(child.args)
                    lines.append(f"      def {child.name}({args}): ...")
                    func_doc = ast.get_docstring(child)
                    if func_doc and include_docs:
                        formatted_doc = "\n".join(f"          {line}" for line in func_doc.strip().split("\n"))
                        lines.append(f'          """\n{formatted_doc}\n          """')

        elif isinstance(item, ast.FunctionDef):
            args = ast.unparse(item.args)
            lines.append(f"  def {item.name}({args}): ...")
            func_doc = ast.get_docstring(item)
            if func_doc and include_docs:
                formatted_doc = "\n".join(f"      {line}" for line in func_doc.strip().split("\n"))
                lines.append(f'          """\n{formatted_doc}\n          """')

    return "\n".join(lines)


def should_be_full(rel_path: Path, full_paths: list[Path]) -> bool:
    """Determines whether a file path should be included in full mode."""
    for full_p in full_paths:
        if rel_path == full_p or full_p in rel_path.parents:
            return True
    return False


def run_static_analysis(target_file: Path, root: Path) -> str:
    """Executes Ruff and Mypy on the target file and returns structured XML output."""
    reports = []

    # 1. Run Ruff
    try:
        res = subprocess.run(
            ["ruff", "check", "--select", "E,F,B,S,UP,I", "--output-format", "json", str(target_file)],
            capture_output=True,
            text=True,
            cwd=root
        )
        if res.stdout.strip():
            try:
                ruff_data = json.loads(res.stdout)
                clean_ruff = [
                    {
                        "line": item.get("location", {}).get("row"),
                        "code": item.get("code"),
                        "message": item.get("message")
                    }
                    for item in ruff_data
                ]
                reports.append(f'  <tool name="ruff">\n    {json.dumps(clean_ruff, indent=2)}\n  </tool>')
            except json.JSONDecodeError:
                reports.append('  <!-- Failed to parse ruff output -->')
    except FileNotFoundError:
        reports.append('  <!-- ruff is not installed or not found in PATH -->')
    except Exception as e:
        reports.append(f'  <!-- Error running ruff: {e} -->')

    # 2. Run Mypy
    try:
        res = subprocess.run(
            ["mypy", "--hide-error-codes", "--no-error-summary", str(target_file)],
            capture_output=True,
            text=True,
            cwd=root
        )
        if res.stdout.strip():
            mypy_lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
            reports.append(f'  <tool name="mypy">\n    {json.dumps(mypy_lines, indent=2)}\n  </tool>')
    except FileNotFoundError:
        reports.append('  <!-- mypy is not installed or not found in PATH -->')
    except Exception as e:
        reports.append(f'  <!-- Error running mypy: {e} -->')

    if not reports:
        return "<static_analysis>\n  <status>No static analysis issues found.</status>\n</static_analysis>"

    return "<static_analysis>\n" + "\n".join(reports) + "\n</static_analysis>"


def get_tokenizer(model_name: str):
    """Attempts to load the matching Hugging Face tokenizer."""
    if not TOKENIZERS_AVAILABLE:
        return None, "tokenizers package not installed"

    hf_repo = MODEL_TOKENIZER_MAP.get(model_name.lower(), model_name)

    try:
        tokenizer = Tokenizer.from_pretrained(hf_repo)
        return tokenizer, hf_repo
    except Exception as e:
        return None, str(e)


def count_tokens(tokenizer, text: str) -> int:
    """Counts or estimates the number of tokens for the given prompt text."""
    if tokenizer:
        return len(tokenizer.encode(text).ids)
    return len(text) // 4


def main():
    parser = argparse.ArgumentParser(
        description="Packs a Python project into a structured & compressed LLM prompt with token counting and review capabilities.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("path", nargs="?", default=".", help="Path to the project root directory (default: .)")
    parser.add_argument(
        "-f", "--full",
        action="append",
        default=[],
        metavar="PATH",
        help="Include specific files (e.g., .md, .yaml) or entire directories in full text mode."
    )
    parser.add_argument(
        "--review",
        type=str,
        default=None,
        metavar="FILE",
        help="Activates code review mode for a target Python file (runs Ruff/Mypy and embeds review instructions)."
    )
    parser.add_argument(
        "-d", "--docstrings",
        action="store_true",
        help="Extracts full docstrings alongside function/class skeletons."
    )
    parser.add_argument(
        "-m", "--model",
        type=str,
        default="gemma4:12b",
        help="Target LLM model identifier (e.g., gemma4:12b, qwen3.5:9b). Default: gemma4:12b"
    )
    parser.add_argument(
        "-c", "--context-window",
        type=int,
        default=65536,
        help="Maximum context window in tokens (default: 65536)."
    )
    parser.add_argument(
        "--no-metadata",
        action="store_true",
        help="Disables automatic inclusion of metadata files like pyproject.toml, requirements.txt, etc."
    )
    args = parser.parse_args()

    root = Path(args.path).resolve()
    ignore_patterns = load_gitignore(root)

    full_paths = []
    explicit_files = []

    # If --review is specified, ensure the target file is included in full text mode
    if args.review:
        review_path = Path(args.review)
        if not review_path.is_absolute():
            review_path = (root / review_path).resolve()
        if review_path.is_file():
            try:
                rel_review = review_path.relative_to(root)
                if rel_review not in full_paths:
                    full_paths.append(rel_review)
                explicit_files.append((rel_review, review_path))
            except ValueError:
                print(f"Error: Review file '{args.review}' is located outside of project root '{root}'.",
                      file=sys.stderr)
                sys.exit(1)
        else:
            print(f"Error: Review file '{review_path}' does not exist.", file=sys.stderr)
            sys.exit(1)

    for fp in args.full:
        resolved = Path(fp).resolve()
        try:
            rel = resolved.relative_to(root)
            if rel not in full_paths:
                full_paths.append(rel)
            if resolved.is_file():
                explicit_files.append((rel, resolved))
        except ValueError:
            full_paths.append(resolved)
            if resolved.is_file():
                explicit_files.append((resolved, resolved))

    buffer = io.StringIO()

    def write(text=""):
        buffer.write(text + "\n")

    write("<review_request>")

    # Prepend system instructions and static analysis results if review mode is active
    if args.review:
        write("<system_instructions>")
        write("You are a Senior Python Code Reviewer and Software Architect.")
        write("Review the target file provided under <files> marked with mode='full'.")
        write(
            "Utilize the deterministic diagnostics in <static_analysis> as initial groundwork (filtering out false positives).")
        write(
            "Use the broader codebase structure and module skeletons to identify interface mismatches or architectural anti-patterns.")
        write("</system_instructions>\n")

        target_file_abs = explicit_files[0][1]  # First explicit file is the review target
        write(run_static_analysis(target_file_abs, root))
        write()

    write("<codebase_overview>")
    write("<directory_tree>")
    write(root.name + "/")
    write(generate_tree(root, ignore_patterns))
    write("</directory_tree>\n")

    # Automatically include metadata files (pyproject.toml, requirements.txt, etc.)
    if not args.no_metadata:
        meta_written = False
        for meta_name in METADATA_FILES:
            meta_path = root / meta_name
            if meta_path.is_file() and not is_ignored(meta_path, root, ignore_patterns):
                if not meta_written:
                    write("<metadata_files>")
                    meta_written = True
                try:
                    content = meta_path.read_text(encoding="utf-8")
                    write(f'<file path="{meta_name}" mode="full">')
                    write(content)
                    write("</file>")
                except Exception as e:
                    write(f'<!-- Error reading metadata {meta_name}: {e} -->')
        if meta_written:
            write("</metadata_files>\n")

    write("<files>")

    # 1. Output non-Python files passed explicitly via -f or --review first
    processed_abs = set()
    for rel_p, abs_p in explicit_files:
        if abs_p.suffix.lower() != ".py" and abs_p.is_file() and abs_p not in processed_abs:
            processed_abs.add(abs_p)
            try:
                write(f'<file path="{rel_p}" mode="full">')
                write(abs_p.read_text(encoding="utf-8"))
                write("</file>\n")
            except Exception as e:
                write(f'<file path="{rel_p}" mode="full">')
                write(f"<!-- Error reading file: {e} -->")
                write("</file>\n")

    # 2. Scan regular Python files (skeleton mode or full mode via -f / --review)
    for path in sorted(root.rglob("*.py")):
        if not is_ignored(path, root, ignore_patterns):
            rel_path = path.relative_to(root)
            is_full_mode = should_be_full(rel_path, full_paths)
            mode_attr = ' mode="full"' if is_full_mode else ' mode="skeleton"'

            write(f'<file path="{rel_path}"{mode_attr}>')
            if is_full_mode:
                try:
                    write(path.read_text(encoding="utf-8"))
                except Exception as e:
                    write(f"<!-- Error reading file: {e} -->")
            else:
                write(extract_skeleton(rel_path, path, include_docs=args.docstrings))
            write("</file>\n")

    write("</files>")
    write("</codebase_overview>")
    write("</review_request>")

    prompt_content = buffer.getvalue()
    sys.stdout.write(prompt_content)

    # Load tokenizer and perform token counting
    tokenizer, source_info = get_tokenizer(args.model)
    num_tokens = count_tokens(tokenizer, prompt_content)
    pct = (num_tokens / args.context_window) * 100

    if tokenizer:
        token_status = f"Exact ({source_info})"
    else:
        token_status = f"Estimated (~4 chars/token) [Reason: {source_info}]"

    status = f"\n[py2prompt] Model: {args.model} | Tokens ({token_status}): {num_tokens:,} / {args.context_window:,} ({pct:.1f}%)"

    if num_tokens > args.context_window:
        status += " ⚠️ WARNING: Context window exceeded!"

    print(status, file=sys.stderr)


if __name__ == "__main__":
    main()