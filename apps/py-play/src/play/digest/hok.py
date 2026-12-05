"""HOK-Elanto "Bonus tuplana" (double S-Bonus) campaigns; the page is server-rendered."""

from bs4 import BeautifulSoup

from play.httpclient import client

PAGE_URL = "https://hok-elanto.fi/ajankohtaista/ajankohtaista-asiakasomistajalle"


async def fetch_page() -> str:
    async with client(timeout=12) as c:
        r = await c.get(PAGE_URL)
        r.raise_for_status()
        return r.text


def _section_lines(heading) -> list[str]:
    """Text lines of the elements after `heading`, up to the next h2."""
    lines = []
    for el in heading.find_next_siblings():
        if el.name == "h2":
            break  # next section, e.g. an unrelated promo
        if el.name in ("ul", "ol"):
            lines += [li.get_text(" ", strip=True) for li in el.find_all("li")]
        else:
            lines += el.get_text().splitlines()
    return [" ".join(line.split()) for line in lines]


def parse_campaigns(html: str) -> list[str]:
    """Active campaigns; [] when none. Raises if the section itself is gone."""
    soup = BeautifulSoup(html, "html.parser")
    heading = next(
        (h for h in soup.find_all("h2") if "tuplana" in h.get_text().lower()), None
    )
    if heading is None:
        raise ValueError("Bonus tuplana section not found")
    lines = _section_lines(heading)
    # campaigns follow "Ajankohtaiset Bonus tuplana -kampanjat:"; before it is the intro
    start = next((i for i, x in enumerate(lines) if "kampanjat:" in x.lower()), None)
    if start is None:
        raise ValueError("Bonus tuplana campaign list not found")
    campaigns, in_sublist = [], False
    for line in lines[start + 1 :]:
        if not line:
            continue
        dashed = line.startswith(("-", "–"))
        line = line.lstrip("-–").strip()
        if line.endswith(":"):
            in_sublist = True  # e.g. "Mukana olevat ravintolat:", then a dash list
            continue
        if in_sublist and dashed:
            continue
        in_sublist = False
        if (
            len(line) > 5
            and "ei kampanjoita" not in line.lower()
            and line not in campaigns
        ):
            campaigns.append(line)
    return campaigns


async def get_campaigns() -> list[str]:
    return parse_campaigns(await fetch_page())
