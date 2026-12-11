from django.test import SimpleTestCase, TestCase

from manuscript.document_groups import (
    FULL_ARTICLE_TYPES,
    SHARED_ARTICLE_TYPES,
    SIMPLE_ARTICLE_TYPES,
    DocumentGroup,
    article_types_for,
    document_group_for,
    is_simple,
    required_related_article_type,
)
from manuscript.models import ArticleType, Manuscript


class DocumentGroupForTests(SimpleTestCase):
    def test_full_types_belong_to_group_a(self):
        for code in FULL_ARTICLE_TYPES:
            self.assertEqual(document_group_for(code), DocumentGroup.FULL, code)

    def test_simple_types_belong_to_group_b(self):
        for code in SIMPLE_ARTICLE_TYPES:
            self.assertEqual(document_group_for(code), DocumentGroup.SIMPLE, code)

    def test_unknown_or_empty_type_defaults_to_group_a(self):
        self.assertEqual(document_group_for(""), DocumentGroup.FULL)
        self.assertEqual(document_group_for(None), DocumentGroup.FULL)
        self.assertEqual(document_group_for("x-type"), DocumentGroup.FULL)

    def test_groups_do_not_overlap(self):
        self.assertFalse(set(FULL_ARTICLE_TYPES) & set(SIMPLE_ARTICLE_TYPES))

    def test_shared_types_are_offered_in_both_groups(self):
        for code in SHARED_ARTICLE_TYPES:
            self.assertIn(code, article_types_for(DocumentGroup.FULL))
            self.assertIn(code, article_types_for(DocumentGroup.SIMPLE))

    def test_required_related_article_type(self):
        self.assertEqual(
            required_related_article_type("correction"), "corrected-article"
        )
        self.assertEqual(
            required_related_article_type("retraction"), "retracted-article"
        )
        self.assertEqual(required_related_article_type("letter"), "article")
        self.assertIsNone(required_related_article_type("editorial"))

    def test_is_simple(self):
        self.assertTrue(is_simple(Manuscript(document_group=DocumentGroup.SIMPLE)))
        self.assertFalse(is_simple(Manuscript(document_group=DocumentGroup.FULL)))


class DocumentGroupSeedTests(TestCase):
    def test_every_grouped_type_is_seeded(self):
        seeded = set(ArticleType.objects.values_list("code", flat=True))
        grouped = set(FULL_ARTICLE_TYPES) | set(SIMPLE_ARTICLE_TYPES)
        self.assertFalse(grouped - seeded)

    def test_new_manuscript_defaults_to_group_a(self):
        manuscript = Manuscript.objects.create(title="Sample")
        self.assertEqual(manuscript.document_group, DocumentGroup.FULL)
