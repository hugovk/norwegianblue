"""
Python interface to endoflife.date API
https://endoflife.date/docs/api/
"""

from __future__ import annotations

__lazy_modules__ = {"datetime", "termcolor"}

import datetime as dt
import sys
from functools import cache

from termcolor import bold, can_colorize, colored

from . import _version

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any

__version__ = _version.__version__

__all__ = ["__version__"]

BASE_URL = "https://endoflife.date/api/"

_verbose = False


def _print_verbose(*args: Any, **kwargs: Any) -> None:
    """Print to stderr if verbose"""
    if _verbose:
        print(*args, file=sys.stderr, **kwargs)


def error_404_text(product: str, suggestion: str) -> str:
    return f"Product '{product}' not found, run 'eol all' for list." + (
        f" Did you mean: '{suggestion}'?" if suggestion else ""
    )


class ProductNotFoundError(ValueError):
    def __init__(self, product: str, suggestion: str) -> None:
        self.suggestion = suggestion
        super().__init__(error_404_text(product, suggestion))


def norwegianblue(
    product: str = "all",
    format: str | None = "pretty",
    color: str = "yes",
    show_title: bool = False,
) -> str | list[dict]:
    """Return the releases for a product or a single product@cycle."""
    product, separator, cycle = product.partition("@")
    if separator and (not product or not cycle or product.lower() == "all"):
        msg = "Use product@cycle to select a single release."
        raise ValueError(msg)

    if format == "md":
        format = "markdown"
    if product == "norwegianblue":
        from ._data import prefix, res
    else:
        from . import _cache

        url = BASE_URL + product.lower() + ".json"
        cache_file = _cache.filename(product)
        _print_verbose(f"Human URL:\thttps://endoflife.date/{product.lower()}")
        _print_verbose(f"API URL:\t{url}")
        _print_verbose(
            "Source URL:\thttps://github.com/endoflife-date/endoflife.date/"
            f"blob/master/products/{product.lower()}.md",
        )
        _print_verbose(f"Cache file:\t{cache_file}")

        res = []
        if cache_file.is_file():
            _print_verbose("Cache file exists")
            res = _cache.load(cache_file)

    if not res:
        # No cache, or couldn't load cache
        import json

        import urllib3

        r = urllib3.request(
            "GET",
            url,
            headers={"User-Agent": f"norwegianblue/{__version__}"},
            redirect=True,
        )

        _print_verbose("HTTP status code:", r.status)
        if r.status == 404:
            raise ProductNotFoundError(product, suggest_product(product))

        # Raise if we made a bad request
        # (4XX client error or 5XX server error response)
        if r.status >= 400:
            msg = f"HTTP {r.status} error for url: {url}"
            raise urllib3.exceptions.HTTPError(msg)

        res = json.loads(r.data.decode("utf-8"))

        _cache.save(cache_file, res)

    if separator:
        # Match the original cycle before adding LTS labels or formatting links.
        res = [row for row in res if str(row["cycle"]) == cycle]
        if not res:
            msg = f"Cycle '{cycle}' not found for '{product}'."
            raise ValueError(msg)

    if format == "json":
        import json

        return json.dumps(res)

    data: list[dict] = list(res)

    if format is None:
        return data

    if product == "all":
        return "\n".join(data)  # type: ignore[arg-type]

    data = _ltsify(data)
    if color != "no" and format != "yaml":
        data = _colourify(data, is_html=format == "html")

    if format in ("pretty", "markdown", "rst", "html"):
        link_format = format
        if format == "pretty" and not can_colorize(no_color=color == "no"):
            # OSC 8 terminal hyperlinks are escape sequences like colours: only emit
            # them when colour would be, so piped or redirected output stays plain text
            link_format = "text"
        data = linkify(data, link_format)

    output = _tabulate(data, format, color, product if show_title else None)
    _print_verbose("")

    if product == "norwegianblue":
        return prefix + output

    return output


def _hyperlink(text: str, url: str, format_: str) -> str:
    """Return text as a hyperlink in the given format, or plain for other formats"""
    if format_ == "pretty":
        # OSC 8 terminal hyperlink
        return f"\033]8;;{url}\033\\{text}\033]8;;\033\\"
    if format_ == "markdown":
        return f"[{text}]({url})"
    if format_ == "rst":
        return f"`{text} <{url}>`__"
    if format_ == "html":
        return f'<a href="{url}">{text}</a>'
    return text


def _pep_link(pep: str) -> tuple[str, str] | None:
    """For a PEP reference like 'PEP-0790', return ('PEP 790', its URL)"""
    import re

    match = re.fullmatch(r"PEP[- ]?(\d+)", pep.strip(), flags=re.IGNORECASE)
    if not match:
        return None

    number = int(match[1])
    return f"PEP {number}", f"https://peps.python.org/pep-{number:04d}/"


def linkify(data: list[dict], format_: str) -> list[dict]:
    """Add hyperlinks: the cycle links to its 'link' (then remove the link column),
    and a 'pep' like PEP-0790 is shown as PEP 790 linking to peps.python.org"""
    for cycle in data:
        if "link" in cycle:
            if cycle["link"]:
                cycle["cycle"] = _hyperlink(cycle["cycle"], cycle["link"], format_)
            cycle.pop("link")

        if isinstance(cycle.get("pep"), str) and (link := _pep_link(cycle["pep"])):
            cycle["pep"] = _hyperlink(*link, format_)

    return data


def all_products() -> list[str]:
    """Get all known products from the API or cache"""
    result = norwegianblue("all")
    assert isinstance(result, str)
    return result.splitlines()


@cache
def suggest_product(product: str) -> str:
    """Provide the best suggestion based on a typed product"""
    import difflib

    # Find the closest match
    matches = difflib.get_close_matches(product, all_products(), n=1)
    result = matches[0] if matches else ""
    _print_verbose("Suggestion:", result)
    return result


def _ltsify(data: list[dict]) -> list[dict]:
    """If a cycle is LTS, append LTS to the cycle version and remove the LTS column"""
    for cycle in data:
        if "lts" in cycle:
            if cycle["lts"]:
                cycle["cycle"] = f"{cycle['cycle']} LTS"
            cycle.pop("lts")
    return data


def _colourify(data: list[dict], *, is_html: bool = False) -> list[dict]:
    """Add colour to dates:
    red: in the past
    yellow: will pass in six months
    green: will pass after six months

    The cycle name is coloured to match the eol column.
    """
    now = dt.datetime.now(dt.UTC)
    six_months_from_now = now + dt.timedelta(days=180)

    for cycle in data:
        for property_ in ("discontinued", "support", "eol", "extendedSupport"):
            if property_ not in cycle:
                continue

            # Handle Boolean
            if isinstance(cycle[property_], bool):
                if property_ in ("support", "extendedSupport"):
                    colour = "green" if cycle[property_] else "red"
                else:  # "discontinued" or "eol"
                    colour = "red" if cycle[property_] else "green"
            else:
                # Handle date
                # Convert "2020-01-01" string to datetime
                when = dt.datetime.fromisoformat(cycle[property_]).replace(
                    tzinfo=dt.UTC
                )
                if when < now:
                    colour = "red"
                elif when < six_months_from_now:
                    colour = "yellow"
                else:
                    colour = "green"

            cycle[property_] = _apply_colour(cycle[property_], colour, is_html=is_html)
            if property_ == "eol":
                cycle["cycle"] = _apply_colour(cycle["cycle"], colour, is_html=is_html)
    return data


def _apply_colour(text: str, colour: str, *, is_html: bool = False) -> str:
    if is_html:
        return f'<font color="{colour}">{text}</font>'

    return colored(text, colour)


def _tabulate(
    data: list[dict],
    format_: str = "markdown",
    color: str = "yes",
    title: str | None = None,
) -> str:
    """Return data in specified format"""

    # Rename some headers
    for row in data:
        if "releaseDate" in row:
            row["release"] = row.pop("releaseDate")
        if "latestReleaseDate" in row:
            row["latest release"] = row.pop("latestReleaseDate")
        if "extendedSupport" in row:
            row["extended support"] = row.pop("extendedSupport")

    headers = sorted(set().union(*(d.keys() for d in data)))

    # Skip some headers, only used internally at https://endoflife.date
    for header in ("cycleShortHand", "latestShortHand", "releaseLabel"):
        if header in headers:
            headers.remove(header)

    # Put headers in preferred order, with the rest at the end
    new_headers = []
    for preferred in (
        "cycle",
        "codename",
        "release",
        "latest",
        "latest release",
        "discontinued",
        "support",
        "eol",
        "extended support",
    ):
        if preferred in headers:
            new_headers.append(preferred)
            headers.remove(preferred)
    headers = new_headers + headers

    if format_ == "yaml":
        return _yaml(headers, data, title)
    else:
        return _prettytable(headers, data, format_, color, title)


def _prettytable(
    headers: list[str],
    data: list[dict],
    format_: str,
    color: str = "yes",
    title: str | None = None,
) -> str:
    from prettytable import PrettyTable, TableStyle

    table = PrettyTable()
    if format_ == "html":
        table.border = False
    elif format_ == "markdown":
        table.set_style(TableStyle.MARKDOWN)
    elif format_ == "pretty":
        table.set_style(TableStyle.SINGLE_BORDER)
    elif format_ == "rst":
        table.set_style(TableStyle.RST)
    do_color = color != "no" and format_ == "pretty"

    for header in headers:
        left_align = header in ("cycle", "latest", "link")
        display_header = bold(header) if do_color else header
        col_data = [row.get(header, "") for row in data]
        table.add_column(display_header, col_data)

        if left_align:
            table.align[display_header] = "l"

    if format_ == "html":
        return table.get_html_string(title=title, format=True, escape_data=False)
    if format_ in ("csv", "tsv"):
        import csv

        delimiter = "\t" if format_ == "tsv" else ","
        return table.get_csv_string(quoting=csv.QUOTE_ALL, delimiter=delimiter)

    title_prefix = ""
    if title:
        if format_ == "markdown":
            title_prefix = f"## {title}\n\n"
        else:
            table.title = bold(title) if do_color else title

    return title_prefix + table.get_string()


def _yaml(headers: list[str], data: list[dict], title: str | None = None) -> str:
    import yaml

    rows = [{header: row.get(header, "") for header in headers} for row in data]
    obj = {title: rows} if title else rows
    return yaml.dump(obj, allow_unicode=True, default_flow_style=False)
