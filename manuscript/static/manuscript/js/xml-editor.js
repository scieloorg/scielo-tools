(function () {
    const cm = window.ScieloCodeMirror;
    if (!cm) {
        return;
    }

    const views = new WeakMap();
    const refTypes = [
        "aff",
        "app",
        "author-notes",
        "bibr",
        "bio",
        "contrib",
        "corresp",
        "fig",
        "fn",
        "kwd",
        "other",
        "sec",
        "table",
        "table-fn",
    ];
    const publicationTypes = [
        "book",
        "confproc",
        "data",
        "database",
        "journal",
        "legal-doc",
        "letter",
        "newspaper",
        "other",
        "patent",
        "preprint",
        "report",
        "software",
        "thesis",
        "webpage",
    ];
    const attributes = [
        { name: "id", global: true },
        { name: "xml:lang", global: true },
        { name: "specific-use", global: true },
        { name: "content-type", global: true },
        { name: "rid" },
        { name: "ref-type", values: refTypes },
        { name: "xlink:href" },
        { name: "ext-link-type", values: ["uri", "doi"] },
        { name: "pub-id-type", values: ["doi", "pmid", "pmcid", "other"] },
        {
            name: "publication-type",
            values: publicationTypes,
        },
        {
            name: "person-group-type",
            values: ["author", "editor", "translator", "compiler"],
        },
        {
            name: "contrib-type",
            values: ["author", "editor", "translator", "compiler"],
        },
        {
            name: "date-type",
            values: ["received", "accepted", "rev-recd", "pub"],
        },
        { name: "article-type" },
        { name: "dtd-version" },
        { name: "xmlns:xlink" },
        { name: "xmlns:mml" },
        { name: "license-type" },
        { name: "units", values: ["pages"] },
        { name: "name-style" },
        { name: "calendar" },
        { name: "iso-8601-date" },
    ];
    const elementAttributes = {
        xref: ["rid", "ref-type"],
        "ext-link": ["ext-link-type", "xlink:href"],
        "pub-id": ["pub-id-type"],
        "element-citation": ["publication-type"],
        "person-group": ["person-group-type"],
        contrib: ["contrib-type"],
        date: ["date-type", "calendar", "iso-8601-date"],
        "pub-date": ["date-type", "calendar", "iso-8601-date"],
        graphic: ["xlink:href"],
        "inline-graphic": ["xlink:href"],
        media: ["xlink:href"],
        license: ["license-type"],
        article: ["article-type", "dtd-version", "xmlns:xlink", "xmlns:mml"],
        "sub-article": ["article-type"],
        size: ["units"],
    };
    const elementNames = [
        "ack",
        "addr-line",
        "aff",
        "alt-title",
        "alternatives",
        "app",
        "app-group",
        "article",
        "article-categories",
        "article-id",
        "article-meta",
        "article-title",
        "author-notes",
        "award-group",
        "award-id",
        "back",
        "bio",
        "body",
        "bold",
        "boxed-text",
        "caption",
        "city",
        "col",
        "colgroup",
        "collab",
        "comment",
        "conf-date",
        "conf-loc",
        "conf-name",
        "conf-num",
        "conf-sponsor",
        "contrib",
        "contrib-group",
        "copyright-statement",
        "copyright-year",
        "corresp",
        "country",
        "counts",
        "data-title",
        "date",
        "date-in-citation",
        "day",
        "def",
        "def-item",
        "def-list",
        "degrees",
        "disp-formula",
        "disp-quote",
        "edition",
        "element-citation",
        "elocation-id",
        "email",
        "equation-count",
        "etal",
        "ext-link",
        "fig",
        "fig-count",
        "fig-group",
        "fn",
        "fn-group",
        "fpage",
        "front",
        "front-stub",
        "funding-group",
        "funding-source",
        "given-names",
        "graphic",
        "history",
        "inline-formula",
        "inline-graphic",
        "institution",
        "issn",
        "issue",
        "italic",
        "journal-id",
        "journal-meta",
        "journal-title",
        "journal-title-group",
        "kwd",
        "kwd-group",
        "label",
        "license",
        "license-p",
        "list",
        "list-item",
        "lpage",
        "media",
        "mixed-citation",
        "monospace",
        "month",
        "name",
        "named-content",
        "notes",
        "on-behalf-of",
        "p",
        "page-count",
        "page-range",
        "part-title",
        "permissions",
        "person-group",
        "postal-code",
        "prefix",
        "principal-award-recipient",
        "product",
        "pub-date",
        "pub-id",
        "publisher",
        "publisher-loc",
        "publisher-name",
        "ref",
        "ref-count",
        "ref-list",
        "related-article",
        "related-object",
        "response",
        "role",
        "season",
        "sec",
        "sec-meta",
        "self-uri",
        "series",
        "sig-block",
        "size",
        "source",
        "state",
        "string-name",
        "sub",
        "sub-article",
        "subj-group",
        "subject",
        "subtitle",
        "suffix",
        "sup",
        "surname",
        "table",
        "table-count",
        "table-wrap",
        "table-wrap-group",
        "tbody",
        "td",
        "term",
        "tfoot",
        "th",
        "thead",
        "title",
        "title-group",
        "tr",
        "trans-abstract",
        "trans-subtitle",
        "trans-title",
        "trans-title-group",
        "underline",
        "verse-group",
        "verse-line",
        "volume",
        "xref",
        "year",
    ];
    const elements = elementNames.map((name) => {
        const spec = { name: name };
        if (elementAttributes[name]) {
            spec.attributes = elementAttributes[name];
        }
        return spec;
    });

    function mount(textarea) {
        if (textarea.dataset.xmlEditorMounted) {
            return;
        }
        textarea.dataset.xmlEditorMounted = "true";
        const readonly = textarea.readOnly;
        const rows = Number(textarea.getAttribute("rows")) || 16;
        const minHeight = `${Math.max(rows, 8) * 1.35}rem`;
        const host = document.createElement("div");
        host.className = "manuscript-xml-editor";
        textarea.before(host);
        const view = new cm.EditorView({
            doc: textarea.value,
            parent: host,
            extensions: [
                cm.basicSetup,
                cm.xml({
                    elements: elements,
                    attributes: attributes,
                    autoCloseTags: !readonly,
                }),
                cm.EditorView.lineWrapping,
                cm.EditorState.readOnly.of(readonly),
                cm.EditorView.editable.of(!readonly),
                cm.EditorView.contentAttributes.of({
                    "aria-label":
                        textarea.getAttribute("aria-label") ||
                        textarea.name ||
                        "XML",
                }),
                cm.EditorView.theme({
                    "&": {
                        width: "100%",
                        border: "1px solid var(--scielo-border, #ced4da)",
                        borderRadius: "var(--scielo-radius, 0.25rem)",
                        background: "var(--scielo-white, #fff)",
                    },
                    "&.cm-focused": {
                        outline: "0",
                        borderColor: "var(--scielo-interaction, #0d6efd)",
                        boxShadow:
                            "0 0 0 0.2rem var(--scielo-focus, rgba(13, 110, 253, 0.25))",
                    },
                    ".cm-scroller": {
                        fontFamily:
                            "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace",
                        fontSize: "0.85rem",
                        lineHeight: "1.45",
                        minHeight: minHeight,
                        maxHeight: "32rem",
                        overflow: "auto",
                    },
                    ".cm-content": {
                        minHeight: minHeight,
                    },
                }),
                cm.EditorView.updateListener.of((update) => {
                    if (update.docChanged) {
                        textarea.value = update.state.doc.toString();
                    }
                }),
            ],
        });
        views.set(textarea, view);
        textarea.classList.add("manuscript-xml-preview--mounted");
        textarea.setAttribute("aria-hidden", "true");
        textarea.tabIndex = -1;
        const form = textarea.form;
        if (form && !readonly) {
            form.addEventListener("submit", () => {
                textarea.value = view.state.doc.toString();
            });
        }
        window.requestAnimationFrame(() => {
            view.requestMeasure();
        });
    }

    function mountVisible(root) {
        (root || document)
            .querySelectorAll("textarea.manuscript-xml-preview")
            .forEach((textarea) => {
                if (textarea.closest("[hidden]")) {
                    return;
                }
                const created = !textarea.dataset.xmlEditorMounted;
                mount(textarea);
                if (!created) {
                    const view = views.get(textarea);
                    if (view) {
                        view.requestMeasure();
                    }
                }
            });
    }

    document.addEventListener("click", (event) => {
        const tab = event.target.closest("[data-manuscript-source-tab]");
        if (!tab) {
            return;
        }
        const root = tab.closest("[data-manuscript-source-tabs]");
        if (!root) {
            return;
        }
        mountVisible(root);
    });

    mountVisible(document);
})();
