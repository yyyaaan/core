import pytest

from play.digest.hok import parse_campaigns


@pytest.mark.parametrize(
    "fixture, expected",
    [
        (
            "hok_campaign_li",
            [
                "Prisma Itäkeskus ja Prisma Itäkeskus ruoan verkkokaupan nouto 11.-17.5.2026. HUOM! Kampanja ei koske Prisma.fi ostoja!"
            ],
        ),
        ("hok_dash_none", []),  # "- Ei kampanjoita tällä hetkellä."
        ("hok_other_promo", []),  # unrelated -15% promo in the same article
        ("hok_empty", []),  # empty <li>, as of 2026-10
        (
            "hok_prisma_restaurants",  # plain line + restaurant dash list, as of 2026-12
            [
                "HOK-Elannon Prismat, ruoan verkkokauppa sekä kampanjassa mukana olevat ravintolat ke-su 2.–6.12.2026.",
                "Huom! Kampanja ei koske prisma.fi-ostoja, ei kotiin kuljetettuna eikä myymälästä noudettuna.",
            ],
        ),
    ],
)
def test_parse_campaigns(fixture_text, fixture, expected):
    assert parse_campaigns(fixture_text(f"{fixture}.html")) == expected


def test_dash_lines_in_spans():
    html = "<article><h2>Bonus tuplana</h2><span>Ajankohtaiset Bonus tuplana -kampanjat:\n- Prisma Kaari 1.-3.6.\n- Sokos 2.6.</span></article>"
    assert parse_campaigns(html) == ["Prisma Kaari 1.-3.6.", "Sokos 2.6."]


@pytest.mark.parametrize(
    "html",
    [
        "<article><h2>Muut edut</h2></article>",
        "<article><h2>Bonus tuplana</h2><span>Intro only</span></article>",
    ],
)
def test_missing_section_raises(html):
    with pytest.raises(ValueError):
        parse_campaigns(html)
