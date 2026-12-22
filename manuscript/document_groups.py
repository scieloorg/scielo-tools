"""Grupos estruturais de documentos para a marcação XML.

Grupo A (completo): árvore XML completa, com resumo, palavras-chave,
histórico, seções e lista de referências.

Grupo B (simples): texto corrido, notas administrativas, diálogos ou
registros. Dispensam parte dos metadados científicos e costumam
depender de ``<related-article>``.
"""

from django.db import models
from django.utils.translation import gettext_lazy as _


class DocumentGroup(models.TextChoices):
    FULL = "full", _("Documento completo (Grupo A)")
    SIMPLE = "simple", _("Documento simples (Grupo B)")


FULL_ARTICLE_TYPES = (
    "research-article",
    "data-article",
    "review-article",
    "clinical-instruction",
    "case-report",
    "brief-report",
)

SIMPLE_ARTICLE_TYPES = (
    "rapid-communication",
    "editorial",
    "article-commentary",
    "book-review",
    "letter",
    "reply",
    "discussion",
    "oration",
    "obituary",
    "reviewer-report",
    "referee-report",
    "addendum",
    "correction",
    "expression-of-concern",
    "retraction",
    "partial-retraction",
    "in-brief",
    "other",
)

# Tipos que aparecem nos dois grupos. "Ensaio" usa review-article, mas é
# marcado como documento simples. Nesses tipos vale o grupo escolhido no menu.
SHARED_ARTICLE_TYPES = ("review-article",)

# related-article-type obrigatório por article-type
# (packtools, related_article_rules.json).
REQUIRED_RELATED_ARTICLE_TYPE = {
    "correction": "corrected-article",
    "retraction": "retracted-article",
    "partial-retraction": "retracted-article",
    "addendum": "addended-article",
    "expression-of-concern": "object-of-concern",
    "article-commentary": "commentary-article",
    "letter": "article",
    "reviewer-report": "reviewed-article",
}

# Tipos que o packtools dispensa de ter <ref-list>.
REF_LIST_EXEMPT_ARTICLE_TYPES = (
    "correction",
    "retraction",
    "partial-retraction",
    "addendum",
    "expression-of-concern",
    "reviewer-report",
)


def document_group_for(article_type):
    code = str(article_type or "").strip()
    if code in SIMPLE_ARTICLE_TYPES:
        return DocumentGroup.SIMPLE
    return DocumentGroup.FULL


def article_types_for(group):
    if group == DocumentGroup.SIMPLE:
        return SIMPLE_ARTICLE_TYPES + SHARED_ARTICLE_TYPES
    return FULL_ARTICLE_TYPES


def is_simple(manuscript):
    return getattr(manuscript, "document_group", None) == DocumentGroup.SIMPLE


def required_related_article_type(article_type):
    return REQUIRED_RELATED_ARTICLE_TYPE.get(str(article_type or "").strip())
