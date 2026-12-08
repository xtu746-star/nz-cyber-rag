from src.ingest import read_html, slugify

PAGE = b"""<html><body>
<header>Site header</header>
<nav>Menu Home Alerts</nav>
<main>
  <div class="content-intro__breadcrumbs">Protect your organisation</div>
  <div class="content-intro__info"><p>Patching fixes security weaknesses.</p></div>
  <div class="guidance-explore-filters__filter-options"><button>Filter</button></div>
  <article class="main typography">
    <h2>Why patch</h2><p>Apply security updates quickly.</p>
    <script>tracking()</script>
  </article>
</main>
<footer>Footer links</footer>
</body></html>"""


def test_read_html_keeps_article_and_summary():
    text = read_html(PAGE)
    assert "Patching fixes security weaknesses." in text
    assert "Apply security updates quickly." in text
    assert text.index("Patching fixes") < text.index("Why patch")


def test_read_html_drops_menus_scripts_and_footer():
    text = read_html(PAGE)
    for unwanted in ["Site header", "Menu Home", "Footer links", "tracking()", "Filter"]:
        assert unwanted not in text


def test_slugify():
    assert slugify("Keeping personal information safe: a guide") == "keeping-personal-information-safe-a-guide"
