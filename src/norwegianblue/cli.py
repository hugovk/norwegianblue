# PYTHON_ARGCOMPLETE_OK
"""
CLI to show end-of-life dates for a number of products, from https://endoflife.date

For example:

* `eol python` to see Python EOLs
* `eol django@5.1` to see a single release cycle
* `eol ubuntu` to see Ubuntu EOLs
* `eol centos fedora` to see CentOS and Fedora EOLs
* `eol all` or `eol` to list all available products

Something missing? Please contribute! https://endoflife.date/contribute
"""

from __future__ import annotations

__lazy_modules__ = {"argparse", "atexit", "contextlib", "norwegianblue", "termcolor"}

import argparse
import atexit
import contextlib
import os
import sys

from termcolor import yellow

import norwegianblue
from norwegianblue import _cache


def product_completer(**kwargs) -> list[str]:
    """The list of all products to feed autocompletion"""
    return norwegianblue.all_products()


def _spinner() -> contextlib.AbstractContextManager:
    """Return a spinner if we have a TTY to draw it on, else a no-op."""
    stream = sys.stdout if sys.stdout.isatty() else sys.stderr
    if stream.isatty():
        from yaspin import yaspin

        return yaspin(color="yellow", stream=stream)
    return contextlib.nullcontext()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    # Added in Python 3.14
    parser.suggest_on_error = True
    parser.add_argument(
        "product",
        nargs="*",
        default=["all"],
        help="product to check, or 'all' to list all available (default: 'all')",
    ).completer = product_completer  # type: ignore[attr-defined]
    parser.add_argument(
        "-c",
        "--color",
        default="auto",
        choices=("yes", "no", "auto"),
        help="colour the output (default: auto)",
    )
    parser.add_argument(
        "--clear-cache", action="store_true", help="clear cache before running"
    )
    parser.add_argument(
        "--show-title",
        default="auto",
        choices=("yes", "no", "auto"),
        help="show or hide product title, 'auto' to show title "
        "only for multiple products (default: auto)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="print extra messages to stderr",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {norwegianblue.__version__} "
        f"(Python {sys.version.split()[0]})",
    )
    parser.add_argument(
        "-w", "--web", action="store_true", help="open product page in web browser"
    )

    format_group = parser.add_argument_group("formatters")
    format_group = format_group.add_mutually_exclusive_group()

    for name, help_text in (
        ("pretty", "pretty (default)"),
        ("md", "Markdown"),
        ("rst", "reStructuredText"),
        ("json", "JSON"),
        ("csv", "CSV"),
        ("tsv", "TSV"),
        ("html", "HTML"),
        ("yaml", "YAML"),
    ):
        format_group.add_argument(
            f"--{name}",
            action="store_const",
            const=name,
            dest="formatter",
            help=f"output in {help_text}",
        )
    parser.set_defaults(formatter="pretty")
    # argcomplete sets this when the shell is asking for completions,
    # so skip the import on normal runs
    if "_ARGCOMPLETE" in os.environ:
        with contextlib.suppress(ImportError):
            import argcomplete

            argcomplete.autocomplete(parser)
    args = parser.parse_args()
    atexit.register(_cache.clear)

    norwegianblue._verbose = args.verbose
    if args.clear_cache:
        _cache.clear(clear_all=True)

    multiple_products = len(args.product) >= 2
    show_title = (args.show_title == "yes") or (
        multiple_products and args.show_title != "no"
    )

    for product in args.product:
        for retry in (False, True):
            try:
                with _spinner():
                    output = norwegianblue.norwegianblue(
                        product=product,
                        format=args.formatter,
                        color=args.color,
                        show_title=show_title,
                    )
            except ValueError as e:
                suggestion = ""
                if not retry and isinstance(e, norwegianblue.ProductNotFoundError):
                    suggestion = e.suggestion
                prompt = f"{e}{' [Y/n] ' if suggestion else ''}"
                if args.color != "no":
                    prompt = yellow(prompt)
                if not suggestion:
                    print(prompt)
                    break
                if input(prompt) not in ("", "y", "Y"):
                    break
                _, separator, cycle = product.partition("@")
                product = suggestion + separator + cycle
            else:
                print(output)
                if args.web:
                    import webbrowser

                    name = product.partition("@")[0]
                    webbrowser.open_new_tab(f"https://endoflife.date/{name.lower()}")
                break
        print()


if __name__ == "__main__":
    main()
