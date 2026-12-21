from wagtail.images import get_image_model
from wagtail.images.tests.utils import get_test_image_file

from manuscript.models import ManuscriptFigureFile


def sample_article_xml(
    language="pt",
    title="Titulo",
    aff_id="aff1",
    fig_id="f1",
    href="chart.jpg",
    doi="10.1590/test",
    volume="10",
    elocation="e123",
    bibr_rid="B1",
    corresp_id="c01",
):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<article article-type="research-article" dtd-version="1.1"
         specific-use="sps-1.10" xml:lang="{language}"
         xmlns:xlink="http://www.w3.org/1999/xlink">
  <front>
    <journal-meta>
      <journal-title-group>
        <journal-title>Journal</journal-title>
      </journal-title-group>
    </journal-meta>
    <article-meta>
      <article-id pub-id-type="doi">{doi}</article-id>
      <article-categories>
        <subj-group subj-group-type="heading">
          <subject>Article</subject>
        </subj-group>
      </article-categories>
      <title-group>
        <article-title>{title}</article-title>
      </title-group>
      <contrib-group>
        <contrib contrib-type="author">
          <name><surname>Silva</surname></name>
          <xref ref-type="aff" rid="{aff_id}"/>
          <xref ref-type="corresp" rid="{corresp_id}"/>
        </contrib>
      </contrib-group>
      <aff id="{aff_id}"><institution>USP</institution></aff>
      <author-notes>
        <corresp id="{corresp_id}">mail@example.org</corresp>
      </author-notes>
      <pub-date pub-type="epub"><year>2024</year></pub-date>
      <volume>{volume}</volume>
      <elocation-id>{elocation}</elocation-id>
      <history>
        <date date-type="received">
          <year>2024</year><month>01</month><day>02</day>
        </date>
      </history>
      <abstract><p>Abstract.</p></abstract>
      <kwd-group xml:lang="{language}"><kwd>science</kwd></kwd-group>
      <counts><fig-count count="1"/></counts>
    </article-meta>
  </front>
  <body>
    <p>Text <xref ref-type="bibr" rid="{bibr_rid}">1</xref>
    <xref ref-type="fig" rid="{fig_id}"/>.</p>
    <fig id="{fig_id}"><graphic xlink:href="{href}"/></fig>
  </body>
  <back>
    <ack><p>Thanks</p></ack>
    <ref-list>
      <ref id="{bibr_rid}">
        <mixed-citation>Author. Title.</mixed-citation>
        <element-citation publication-type="journal">
          <source>Journal</source>
        </element-citation>
      </ref>
    </ref-list>
  </back>
</article>
"""


def attach_manuscript_figure(manuscript, number=1, href=None, original_name=None):
    href = href or f"fig-{number}.jpg"
    original_name = original_name or href
    image = get_image_model().objects.create(
        title=f"{manuscript.pk} {href}",
        file=get_test_image_file(filename=href),
    )
    figure = ManuscriptFigureFile(
        manuscript=manuscript,
        number=number,
        href=href,
        original_name=original_name,
        sort_order=number,
        image=image,
    )
    figure.save()
    return figure
