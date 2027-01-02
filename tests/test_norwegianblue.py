"""
Unit tests for norwegianblue
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from freezegun import freeze_time
from termcolor import termcolor

import norwegianblue
from norwegianblue import _cache

from .data.expected_output import (
    EXPECTED_CSV,
    EXPECTED_HTML,
    EXPECTED_MD,
    EXPECTED_MD_COLOUR,
    EXPECTED_MD_LOG4J,
    EXPECTED_MD_PYTHON,
    EXPECTED_MD_RHEL,
    EXPECTED_PRETTY,
    EXPECTED_PRETTY_WITH_TITLE,
    EXPECTED_RST,
    EXPECTED_RST_WITH_TITLE,
    EXPECTED_TSV,
)
from .data.sample_response import (
    SAMPLE_RESPONSE_ALL_JSON,
    SAMPLE_RESPONSE_JSON_LOG4J,
    SAMPLE_RESPONSE_JSON_PYTHON,
    SAMPLE_RESPONSE_JSON_RHEL,
    SAMPLE_RESPONSE_JSON_UBUNTU,
)

EXPECTED_HTML_WITH_TITLE = EXPECTED_HTML.replace(
    "<table>",
    "<table>\n    <caption>ubuntu</caption>",
)
EXPECTED_MD_WITH_TITLE = "## ubuntu\n" + EXPECTED_MD


def stub__cache_filename(*args: Any) -> Path:
    return Path("/this/does/not/exist")


def stub__save_cache(*args) -> None:
    pass


def mock_urllib3_response(content: str, status: int = 200) -> mock.Mock:
    """Helper to create a mock urllib3 response."""
    response = mock.Mock()
    response.status = status
    response.data = content.encode()
    return response


def assert_called_with_url(mock_request: mock.Mock, url: str) -> None:
    """Assert that urllib3.request was called once with the given URL."""
    mock_request.assert_called_once_with("GET", url, headers=mock.ANY, redirect=True)


class TestNorwegianBlue:
    def setup_method(self) -> None:
        # Stub caching. Caches are tested in another class.
        self.original__cache_filename = _cache.filename
        self.original__save_cache = _cache.save
        _cache.filename = stub__cache_filename
        _cache.save = stub__save_cache

    def teardown_method(self) -> None:
        # Unstub caching
        _cache.filename = self.original__cache_filename
        _cache.save = self.original__save_cache
        termcolor.can_colorize.cache_clear()

    @freeze_time("2023-11-23")
    @mock.patch.dict(os.environ, {"NO_COLOR": "TRUE"})
    @pytest.mark.parametrize(
        "test_format, test_show_title, expected",
        [
            pytest.param("csv", False, EXPECTED_CSV, id="csv"),
            pytest.param("csv", True, EXPECTED_CSV, id="csv"),
            pytest.param("html", False, EXPECTED_HTML, id="html"),
            pytest.param("html", True, EXPECTED_HTML_WITH_TITLE, id="html"),
            pytest.param("markdown", False, EXPECTED_MD, id="markdown"),
            pytest.param("markdown", True, EXPECTED_MD_WITH_TITLE, id="markdown"),
            pytest.param("pretty", False, EXPECTED_PRETTY, id="pretty"),
            pytest.param("pretty", True, EXPECTED_PRETTY_WITH_TITLE, id="pretty"),
            pytest.param("rst", False, EXPECTED_RST, id="rst"),
            pytest.param("rst", True, EXPECTED_RST_WITH_TITLE, id="rst"),
            pytest.param("tsv", False, EXPECTED_TSV, id="tsv"),
            pytest.param("tsv", True, EXPECTED_TSV, id="tsv"),
        ],
    )
    @mock.patch("urllib3.request")
    def test_norwegianblue_formats(
        self, mock_request, test_format: str, test_show_title: bool, expected: str
    ) -> None:
        # Arrange
        mock_request.return_value = mock_urllib3_response(SAMPLE_RESPONSE_JSON_UBUNTU)

        # Act
        output = norwegianblue.norwegianblue(
            product="ubuntu", format=test_format, show_title=test_show_title
        )

        # Assert
        assert output.strip() == expected.strip()
        assert_called_with_url(mock_request, "https://endoflife.date/api/ubuntu.json")

    @pytest.mark.parametrize(
        "cycle", ["5.1", "Surface Laptop (1st gen)", "releng/12.1"]
    )
    @mock.patch("urllib3.request")
    def test_single_cycle(self, mock_request, cycle: str) -> None:
        selected = {"cycle": cycle, "lts": True}
        rows = [{"cycle": cycle + "0"}, selected]
        mock_request.return_value = mock_urllib3_response(json.dumps(rows))

        output = norwegianblue.norwegianblue(f"product@{cycle}", format="json")

        assert json.loads(output) == [selected]
        assert_called_with_url(mock_request, "https://endoflife.date/api/product.json")

    @mock.patch("urllib3.request")
    def test_single_cycle_lts(self, mock_request) -> None:
        mock_request.return_value = mock_urllib3_response(SAMPLE_RESPONSE_JSON_UBUNTU)

        output = norwegianblue.norwegianblue("ubuntu@22.04", format="md", color="no")

        assert "22.04 LTS" in output
        assert "20.04" not in output
        assert_called_with_url(mock_request, "https://endoflife.date/api/ubuntu.json")

    @mock.patch("urllib3.request")
    def test_unknown_cycle(self, mock_request) -> None:
        mock_request.return_value = mock_urllib3_response(SAMPLE_RESPONSE_JSON_UBUNTU)
        with pytest.raises(ValueError, match="Cycle '22' not found for 'ubuntu'"):
            norwegianblue.norwegianblue("ubuntu@22", format=None)
        assert_called_with_url(mock_request, "https://endoflife.date/api/ubuntu.json")

    @pytest.mark.parametrize("product", ["@5.1", "django@", "all@5.1"])
    @mock.patch("urllib3.request")
    def test_invalid_cycle_query(self, mock_request, product: str) -> None:
        with pytest.raises(ValueError, match="product@cycle"):
            norwegianblue.norwegianblue(product)
        mock_request.assert_not_called()

    @mock.patch("urllib3.request")
    def test_corrected_product_keeps_cycle(self, mock_request, capsys) -> None:
        from norwegianblue import cli

        mock_request.side_effect = [
            mock_urllib3_response("", status=404),
            mock_urllib3_response(SAMPLE_RESPONSE_JSON_UBUNTU),
        ]
        with (
            mock.patch("sys.argv", ["eol", "ubunt@22.04", "--json", "--web"]),
            mock.patch("atexit.register"),
            mock.patch("norwegianblue.suggest_product", return_value="ubuntu"),
            mock.patch("builtins.input", return_value="y"),
            mock.patch("webbrowser.open_new_tab") as open_tab,
        ):
            cli.main()

        assert json.loads(capsys.readouterr().out) == [
            json.loads(SAMPLE_RESPONSE_JSON_UBUNTU)[0]
        ]
        open_tab.assert_called_once_with("https://endoflife.date/ubuntu")

    @freeze_time("2023-11-23")
    @mock.patch("urllib3.request")
    def test_norwegianblue_no_format(self, mock_request) -> None:
        # Arrange
        mock_request.return_value = mock_urllib3_response(SAMPLE_RESPONSE_JSON_UBUNTU)

        # Act
        output = norwegianblue.norwegianblue(product="ubuntu", format=None)

        # Assert
        assert output[0] == {
            "cycle": "22.04",
            "codename": "Jammy Jellyfish",
            "support": "2027-04-02",
            "eol": "2032-04-01",
            "lts": True,
            "latest": "22.04",
            "link": "https://wiki.ubuntu.com/JammyJellyfish/ReleaseNotes/",
            "releaseDate": "2022-04-21",
        }
        assert_called_with_url(mock_request, "https://endoflife.date/api/ubuntu.json")

    @mock.patch.dict(os.environ, {"NO_COLOR": "TRUE"})
    @pytest.mark.parametrize(
        "test_product, sample_response, expected",
        [
            pytest.param(
                "log4j", SAMPLE_RESPONSE_JSON_LOG4J, EXPECTED_MD_LOG4J, id="log4j"
            ),
            pytest.param(
                "python", SAMPLE_RESPONSE_JSON_PYTHON, EXPECTED_MD_PYTHON, id="python"
            ),
            pytest.param(
                "rhel", SAMPLE_RESPONSE_JSON_RHEL, EXPECTED_MD_RHEL, id="rhel"
            ),
        ],
    )
    @mock.patch("urllib3.request")
    def test_norwegianblue_products(
        self, mock_request, test_product: str, sample_response: str, expected: str
    ) -> None:
        """Test other headers not present in Ubuntu:
        * rename of releaseDate and latestReleaseDate headers (Python)
        * skip of cycleShortHand (Log4j)"""
        # Arrange
        mock_request.return_value = mock_urllib3_response(sample_response)

        # Act
        output = norwegianblue.norwegianblue(product=test_product, format="markdown")

        # Assert
        assert output.strip() == expected.strip()
        assert_called_with_url(
            mock_request, f"https://endoflife.date/api/{test_product}.json"
        )

    @mock.patch.dict(os.environ, {"NO_COLOR": "TRUE"})
    @mock.patch("urllib3.request")
    def test_norwegianblue_no_color(self, mock_request) -> None:
        # Arrange
        expected = EXPECTED_MD
        mock_request.return_value = mock_urllib3_response(SAMPLE_RESPONSE_JSON_UBUNTU)

        # Act
        output = norwegianblue.norwegianblue(product="ubuntu", format="markdown")

        # Assert
        assert output.strip() == expected.strip()
        assert_called_with_url(mock_request, "https://endoflife.date/api/ubuntu.json")

    @freeze_time("2021-09-13")
    @mock.patch.dict(os.environ, {"FORCE_COLOR": "TRUE"})
    @mock.patch("urllib3.request")
    def test_norwegianblue_force_color(self, mock_request) -> None:
        # Arrange
        expected = EXPECTED_MD_COLOUR
        mock_request.return_value = mock_urllib3_response(SAMPLE_RESPONSE_JSON_UBUNTU)

        # Act
        output = norwegianblue.norwegianblue(product="ubuntu", format="md")

        # Assert
        assert output.strip() == expected.strip()
        assert_called_with_url(mock_request, "https://endoflife.date/api/ubuntu.json")

    @mock.patch("urllib3.request")
    def test_norwegianblue_json(self, mock_request) -> None:
        # Arrange
        mock_request.return_value = mock_urllib3_response(SAMPLE_RESPONSE_JSON_UBUNTU)

        # Act
        output = norwegianblue.norwegianblue(product="ubuntu", format="json")

        # Assert
        assert json.loads(output) == json.loads(SAMPLE_RESPONSE_JSON_UBUNTU)
        assert_called_with_url(mock_request, "https://endoflife.date/api/ubuntu.json")

    @freeze_time("2021-06-15")
    @mock.patch.dict(os.environ, {"FORCE_COLOR": "TRUE"})
    def test__colourify(self) -> None:
        # Arrange
        data = [
            {
                "cycle": "21.04 LTS",
                "release": "2021-04-22",
                "support": "2022-01-01",
                "eol": "2022-01-01",
            },
            {
                "cycle": "20.10 LTS",
                "release": "2020-10-22",
                "support": "2021-07-07",
                "eol": "2021-07-07",
            },
            {
                "cycle": "19.10",
                "release": "2019-10-17",
                "support": "2020-07-06",
                "eol": "2020-07-06",
            },
            {
                "cycle": "18.04 LTS",
                "release": "2018-04-26",
                "support": "2020-09-30",
                "eol": "2023-04-02",
            },
        ]
        expected = [
            {
                "cycle": "\x1b[32m21.04 LTS\x1b[0m",  # green
                "release": "2021-04-22",
                "support": "\x1b[32m2022-01-01\x1b[0m",  # green
                "eol": "\x1b[32m2022-01-01\x1b[0m",  # green
            },
            {
                "cycle": "\x1b[33m20.10 LTS\x1b[0m",  # yellow
                "release": "2020-10-22",
                "support": "\x1b[33m2021-07-07\x1b[0m",  # yellow
                "eol": "\x1b[33m2021-07-07\x1b[0m",  # yellow
            },
            {
                "cycle": "\x1b[31m19.10\x1b[0m",  # red
                "release": "2019-10-17",
                "support": "\x1b[31m2020-07-06\x1b[0m",  # red
                "eol": "\x1b[31m2020-07-06\x1b[0m",  # red
            },
            {
                "cycle": "\x1b[32m18.04 LTS\x1b[0m",  # green
                "release": "2018-04-26",
                "support": "\x1b[31m2020-09-30\x1b[0m",  # red
                "eol": "\x1b[32m2023-04-02\x1b[0m",  # green
            },
        ]

        # Act
        output = norwegianblue._colourify(data)

        # Assert
        assert output == expected

    @freeze_time("2021-06-16")
    @mock.patch.dict(os.environ, {"FORCE_COLOR": "TRUE"})
    def test__colourify_boolean_support(self) -> None:
        # Arrange
        data = [
            {
                "cycle": "5.x",
                "eol": False,
                "support": True,
            },
            {
                "cycle": "4.x",
                "eol": "2022-11-01",
                "support": False,
            },
            {
                "cycle": "3.x",
                "eol": "2019-07-24",
                "support": False,
            },
        ]
        expected = [
            {
                "cycle": "\x1b[32m5.x\x1b[0m",  # green
                "eol": "\x1b[32mFalse\x1b[0m",  # green
                "support": "\x1b[32mTrue\x1b[0m",  # green
            },
            {
                "cycle": "\x1b[32m4.x\x1b[0m",  # green
                "eol": "\x1b[32m2022-11-01\x1b[0m",  # green
                "support": "\x1b[31mFalse\x1b[0m",  # red
            },
            {
                "cycle": "\x1b[31m3.x\x1b[0m",  # red
                "eol": "\x1b[31m2019-07-24\x1b[0m",  # red
                "support": "\x1b[31mFalse\x1b[0m",  # red
            },
        ]

        # Act
        output = norwegianblue._colourify(data)

        # Assert
        assert output == expected

    @mock.patch.dict(os.environ, {"FORCE_COLOR": "TRUE"})
    def test__colourify_boolean_eol(self) -> None:
        # Arrange
        data = [
            {"cycle": "1.15", "release": "2020-08-11", "eol": False},
            {"cycle": "1.14", "release": "2020-02-25", "eol": True},
        ]
        expected = [
            # green
            {
                "cycle": "\x1b[32m1.15\x1b[0m",
                "release": "2020-08-11",
                "eol": "\x1b[32mFalse\x1b[0m",
            },
            # red
            {
                "cycle": "\x1b[31m1.14\x1b[0m",
                "release": "2020-02-25",
                "eol": "\x1b[31mTrue\x1b[0m",
            },
        ]

        # Act
        output = norwegianblue._colourify(data)

        # Assert
        assert output == expected

    @freeze_time("2023-11-23")
    @mock.patch.dict(os.environ, {"FORCE_COLOR": "TRUE"})
    def test__colourify_boolean_discontinued(self) -> None:
        # Arrange
        data = [
            {
                "cycle": "iPhone 5C",
                "discontinued": "2025-09-09",
                "eol": True,
            },
            {
                "cycle": "iPhone 5S",
                "discontinued": "2016-03-21",
                "eol": True,
            },
            {
                "cycle": "iPhone 6S / 6S Plus",
                "discontinued": "2018-09-12",
                "eol": False,
            },
            {
                "cycle": "iPhone XR",
                "discontinued": False,
                "eol": False,
            },
            {
                "cycle": "iPhone 11 Pro / 11 Pro Max",
                "discontinued": "2020-10-13",
                "eol": False,
            },
            {
                "cycle": "iPhone 12 Mini / 12 Pro Max",
                "discontinued": True,
                "eol": False,
            },
        ]

        expected = [
            {
                "cycle": "\x1b[31miPhone 5C\x1b[0m",  # red
                "discontinued": "\x1b[32m2025-09-09\x1b[0m",  # green
                "eol": "\x1b[31mTrue\x1b[0m",  # red
            },
            {
                "cycle": "\x1b[31miPhone 5S\x1b[0m",  # red
                "discontinued": "\x1b[31m2016-03-21\x1b[0m",  # red
                "eol": "\x1b[31mTrue\x1b[0m",  # red
            },
            {
                "cycle": "\x1b[32miPhone 6S / 6S Plus\x1b[0m",  # green
                "discontinued": "\x1b[31m2018-09-12\x1b[0m",  # red
                "eol": "\x1b[32mFalse\x1b[0m",  # green
            },
            {
                "cycle": "\x1b[32miPhone XR\x1b[0m",  # green
                "discontinued": "\x1b[32mFalse\x1b[0m",  # red
                "eol": "\x1b[32mFalse\x1b[0m",  # green
            },
            {
                "cycle": "\x1b[32miPhone 11 Pro / 11 Pro Max\x1b[0m",  # green
                "discontinued": "\x1b[31m2020-10-13\x1b[0m",  # red
                "eol": "\x1b[32mFalse\x1b[0m",  # green
            },
            {
                "cycle": "\x1b[32miPhone 12 Mini / 12 Pro Max\x1b[0m",  # green
                "discontinued": "\x1b[31mTrue\x1b[0m",  # red
                "eol": "\x1b[32mFalse\x1b[0m",  # green
            },
        ]

        # Act
        output = norwegianblue._colourify(data)

        # Assert
        assert output == expected

    @mock.patch("urllib3.request")
    def test_all_products(self, mock_request) -> None:
        # Arrange
        expected = """alpine\namazon-linux\nandroid\nbootstrap\ncentos"""
        mock_request.return_value = mock_urllib3_response(SAMPLE_RESPONSE_ALL_JSON)

        # Act
        output = norwegianblue.norwegianblue(product="all")

        # Assert
        assert output == expected
        assert_called_with_url(mock_request, "https://endoflife.date/api/all.json")

    @pytest.mark.parametrize(
        "product, expected",
        [
            (
                "androd",
                (
                    r"Product 'androd' not found, run 'eol all' for list\. "
                    r"Did you mean: 'android'?"
                ),
            ),
            ("julia", r"Product 'julia' not found, run 'eol all' for list\."),
        ],
    )
    @mock.patch("urllib3.request")
    def test_404(self, mock_request, product, expected) -> None:
        # Arrange
        # First call returns 404 for the product, second call returns all products
        mock_response_404 = mock.Mock()
        mock_response_404.status = 404

        mock_response_all = mock.Mock()
        mock_response_all.status = 200
        mock_response_all.data = SAMPLE_RESPONSE_ALL_JSON.encode()

        mock_request.side_effect = [mock_response_404, mock_response_all]

        # Act / Assert
        with pytest.raises(ValueError, match=expected):
            norwegianblue.norwegianblue(product=product)

        # Verify both URLs were called
        assert mock_request.call_count == 2
        url1 = mock_request.call_args_list[0].args[1]
        url2 = mock_request.call_args_list[1].args[1]
        assert url1 == f"https://endoflife.date/api/{product}.json"
        assert url2 == "https://endoflife.date/api/all.json"

    def test_norwegianblue_norwegianblue(self) -> None:
        # Act
        output = norwegianblue.norwegianblue(product="norwegianblue")

        # Assert
        assert "Norwegian Blue" in output

    @pytest.mark.parametrize(
        "format_, expected_cycle, expected_pep",
        [
            (
                "pretty",
                "\033]8;;https://example.com/3.15\033\\3.15\033]8;;\033\\",
                "\033]8;;https://peps.python.org/pep-0790/\033\\PEP 790\033]8;;\033\\",
            ),
            (
                "markdown",
                "[3.15](https://example.com/3.15)",
                "[PEP 790](https://peps.python.org/pep-0790/)",
            ),
            (
                "rst",
                "`3.15 <https://example.com/3.15>`__",
                "`PEP 790 <https://peps.python.org/pep-0790/>`__",
            ),
            (
                "html",
                '<a href="https://example.com/3.15">3.15</a>',
                '<a href="https://peps.python.org/pep-0790/">PEP 790</a>',
            ),
            ("text", "3.15", "PEP 790"),
        ],
    )
    def test_linkify(
        self, format_: str, expected_cycle: str, expected_pep: str
    ) -> None:
        # Arrange
        data = [
            {"cycle": "3.15", "link": "https://example.com/3.15", "pep": "PEP-0790"},
            {"cycle": "3.14", "link": "", "pep": "not a pep"},
            {"cycle": "3.13", "link": None, "pep": None},
        ]

        # Act
        output = norwegianblue.linkify(data, format_)

        # Assert
        assert output == [
            {"cycle": expected_cycle, "pep": expected_pep},
            {"cycle": "3.14", "pep": "not a pep"},
            {"cycle": "3.13", "pep": None},
        ]

    @pytest.mark.parametrize(
        "env, color, expect_links",
        [
            pytest.param({"FORCE_COLOR": "TRUE"}, "auto", True, id="auto-force-env"),
            pytest.param({"NO_COLOR": "TRUE"}, "auto", False, id="auto-no-color-env"),
            pytest.param({}, "yes", False, id="yes-but-not-a-tty"),
            pytest.param({"FORCE_COLOR": "TRUE"}, "no", False, id="no-beats-force-env"),
        ],
    )
    @mock.patch("urllib3.request")
    def test_pretty_terminal_links(
        self, mock_request, env: dict[str, str], color: str, expect_links: bool
    ) -> None:
        """OSC 8 hyperlinks in pretty output follow the same rules as colour:
        'no' suppresses them, otherwise the environment and TTY decide"""
        # Arrange
        mock_request.return_value = mock_urllib3_response(SAMPLE_RESPONSE_JSON_UBUNTU)
        clean_env = {
            "FORCE_COLOR": "",
            "NO_COLOR": "",
            "ANSI_COLORS_DISABLED": "",
            **env,
        }
        termcolor.can_colorize.cache_clear()

        # Act
        with mock.patch.dict(os.environ, clean_env):
            output = norwegianblue.norwegianblue(
                product="ubuntu", format="pretty", color=color
            )
        termcolor.can_colorize.cache_clear()

        # Assert
        assert ("\x1b]8;;" in output) is expect_links
        assert "22.04 LTS" in output

    @pytest.mark.parametrize(
        "pep, expected",
        [
            ("PEP-0790", ("PEP 790", "https://peps.python.org/pep-0790/")),
            ("PEP 790", ("PEP 790", "https://peps.python.org/pep-0790/")),
            ("pep790", ("PEP 790", "https://peps.python.org/pep-0790/")),
            ("PEP-8", ("PEP 8", "https://peps.python.org/pep-0008/")),
            ("790", None),
            ("", None),
        ],
    )
    def test__pep_link(self, pep: str, expected: tuple[str, str] | None) -> None:
        assert norwegianblue._pep_link(pep) == expected

    def test__ltsify(self) -> None:
        # Arrange
        data = [
            {"cycle": "5.3", "eol": "2022-01-01", "lts": False},
            {"cycle": "4.4", "eol": "2023-11-21", "lts": True},
            {"cycle": "4.3", "eol": "2020-07-01", "lts": False},
            {"cycle": "3.4", "eol": "2021-11-01", "lts": True},
        ]
        expected = [
            {"cycle": "5.3", "eol": "2022-01-01"},
            {"cycle": "4.4 LTS", "eol": "2023-11-21"},
            {"cycle": "4.3", "eol": "2020-07-01"},
            {"cycle": "3.4 LTS", "eol": "2021-11-01"},
        ]

        # Act
        output = norwegianblue._ltsify(data)

        # Assert
        assert output == expected
