function mainTitle(marked) {
    const titles = marked.titles || [];
    const main = titles.find((item) => item.kind === "main") || titles[0];
    return main ? main.text || "" : "";
}

function setMainTitle(marked, value) {
    const data = marked;
    data.titles = data.titles || [];
    let main = data.titles.find((item) => item.kind === "main");
    if (!main) {
        main = { kind: "main", text: value, language: "en" };
        data.titles.unshift(main);
    } else {
        main.text = value;
    }
    return data;
}

function articleDoi(marked) {
    const ids = marked.article_ids || [];
    const doi = ids.find((item) => item.pub_id_type === "doi");
    return doi ? doi.value || "" : "";
}

function setArticleDoi(marked, value) {
    const data = marked;
    data.article_ids = data.article_ids || [];
    let doi = data.article_ids.find((item) => item.pub_id_type === "doi");
    if (!doi) {
        doi = { pub_id_type: "doi", value };
        data.article_ids.push(doi);
    } else {
        doi.value = value;
    }
    return data;
}

function defaultAbstractTitle() {
    return manuscriptT("abstract", "Abstract");
}

function defaultKeywordsTitle() {
    return manuscriptT("keywords", "Keywords");
}

function countedLabelText(key, fallback, count) {
    return `${manuscriptT(key, fallback)} (${count})`;
}

function createFrontCollapse(labelDatasetKey) {
    const wrap = document.createElement("details");
    wrap.className = "manuscript-field accordion-item";
    wrap.open = false;
    wrap.dataset.frontCollapse = "1";
    const summary = document.createElement("summary");
    summary.dataset[labelDatasetKey] = "1";
    const body = document.createElement("div");
    body.className = "accordion-body";
    wrap.appendChild(summary);
    wrap.appendChild(body);
    return { wrap, body };
}

function updateAuthorsLabel(authorsWrap) {
    const label = authorsWrap.querySelector("[data-authors-label]");
    const list = authorsWrap.querySelector("[data-authors-list]");
    if (!label || !list) {
        return;
    }
    label.textContent = countedLabelText(
        "authors",
        "Authors",
        list.querySelectorAll("[data-author-row]").length
    );
}

function updateAbstractsLabel(abstractsWrap) {
    const label = abstractsWrap.querySelector("[data-abstracts-label]");
    const list = abstractsWrap.querySelector("[data-abstracts-list]");
    if (!label || !list) {
        return;
    }
    label.textContent = countedLabelText(
        "abstracts",
        "Abstracts",
        list.querySelectorAll("[data-abstract-row]").length
    );
}

function keywordItemCount(list) {
    let total = 0;
    list.querySelectorAll("[data-keyword-row]").forEach((row) => {
        const raw = row.querySelector('[data-field="items"]')?.value || "";
        raw.split(",")
            .map((item) => item.trim())
            .filter(Boolean)
            .forEach(() => {
                total += 1;
            });
    });
    return total;
}

function updateKeywordsLabel(keywordsWrap) {
    const label = keywordsWrap.querySelector("[data-keywords-label]");
    const list = keywordsWrap.querySelector("[data-keywords-list]");
    if (!label || !list) {
        return;
    }
    label.textContent = countedLabelText("keywords", "Keywords", keywordItemCount(list));
}

function historyYear(item) {
    return String((item && item.year) || "").trim();
}

function historyItemsFromMarked(data) {
    const items = [];
    const source =
        Array.isArray(data.history) && data.history.length
            ? data.history
            : Array.isArray(data.dates)
              ? data.dates
              : [];
    source.forEach((item) => {
        if (!item || typeof item !== "object") {
            return;
        }
        const type = String(item.type || item.date_type || "").trim();
        if (!type) {
            return;
        }
        const existing = items.find((row) => String(row.type || row.date_type || "") === type);
        if (!existing) {
            items.push(item);
            return;
        }
        if (!historyYear(existing) && historyYear(item)) {
            items[items.indexOf(existing)] = item;
        }
    });
    (data.pub_dates || []).forEach((item) => {
        if (!item || String(item.type || "").trim() !== "pub" || !historyYear(item)) {
            return;
        }
        const row = {
            type: "pub",
            day: item.day || "",
            month: item.month || "",
            year: item.year || "",
        };
        const existing = items.find((entry) => String(entry.type || "") === "pub");
        if (!existing) {
            items.push(row);
            return;
        }
        if (!historyYear(existing)) {
            items[items.indexOf(existing)] = row;
        }
    });
    return items;
}

function filledHistoryCount(list) {
    let total = 0;
    list.querySelectorAll("[data-history-row]").forEach((row) => {
        const year = (row.querySelector('[data-field="year"]')?.value || "").trim();
        if (year) {
            total += 1;
        }
    });
    return total;
}

function updateHistoryLabel(historyWrap) {
    const label = historyWrap.querySelector("[data-history-label]");
    const list = historyWrap.querySelector("[data-history-list]");
    if (!label || !list) {
        return;
    }
    label.textContent = countedLabelText("history", "History", filledHistoryCount(list));
}

function italicHtml(value) {
    return escapeText(value || "")
        .replace(/\uE000/g, "<em>")
        .replace(/\uE001/g, "</em>")
        .replace(/\n/g, "<br>");
}

function fromRich(node) {
    let out = "";
    node.childNodes.forEach((child) => {
        if (child.nodeType === Node.TEXT_NODE) {
            out += child.textContent;
            return;
        }
        if (child.nodeName === "BR") {
            out += "\n";
            return;
        }
        const name = child.nodeName;
        if (name === "EM" || name === "I") {
            out += `\uE000${fromRich(child)}\uE001`;
            return;
        }
        if (name === "DIV" || name === "P") {
            if (out && !out.endsWith("\n")) {
                out += "\n";
            }
            out += fromRich(child);
            return;
        }
        out += fromRich(child);
    });
    return out.replace(/\uE000\uE001/g, "");
}

function readControl(scope, field) {
    const node = scope.querySelector(`[data-field="${field}"]`);
    if (!node) {
        return "";
    }
    if (node.dataset.rich === "1") {
        return fromRich(node).trim();
    }
    if (node.type === "checkbox") {
        return node.checked;
    }
    return (node.value || "").trim();
}

function appendField(parent, labelKey, fallback, field, value, options) {
    const opts = options || {};
    const wrap = document.createElement("div");
    wrap.className = "manuscript-field";
    const label = document.createElement("label");
    label.className = "form-label";
    label.textContent = manuscriptT(labelKey, fallback);
    wrap.appendChild(label);
    if (opts.rich) {
        const box = document.createElement("div");
        box.className = "form-control manuscript-rich-inline";
        box.contentEditable = "true";
        box.dataset.field = field;
        box.dataset.rich = "1";
        box.innerHTML = italicHtml(value);
        wrap.appendChild(box);
    } else if (opts.area) {
        const box = document.createElement("textarea");
        box.className = "form-control";
        box.rows = opts.rows || 3;
        box.dataset.field = field;
        box.value = value || "";
        wrap.appendChild(box);
    } else if (opts.choices) {
        const box = document.createElement("select");
        box.className = "form-control";
        box.dataset.field = field;
        const choices = opts.choices.slice();
        const current = value || "";
        if (current && !choices.some(([item]) => item === current)) {
            choices.unshift([current, current]);
        }
        choices.forEach(([choiceValue, choiceLabel]) => {
            const option = document.createElement("option");
            option.value = choiceValue;
            option.textContent = choiceLabel;
            option.selected = choiceValue === current;
            box.appendChild(option);
        });
        wrap.appendChild(box);
    } else if (opts.check) {
        wrap.className = "manuscript-field form-check";
        const box = document.createElement("input");
        box.className = "form-check-input";
        box.type = "checkbox";
        box.dataset.field = field;
        box.checked = Boolean(value);
        label.className = "form-check-label";
        wrap.insertBefore(box, label);
    } else {
        const box = document.createElement("input");
        box.className = "form-control";
        box.type = "text";
        box.dataset.field = field;
        box.value = value || "";
        wrap.appendChild(box);
    }
    parent.appendChild(wrap);
    return wrap;
}

function splitList(value, separator) {
    return String(value || "")
        .split(separator)
        .map((item) => item.trim())
        .filter(Boolean);
}

function clonedAt(list, index) {
    if (!Array.isArray(list) || index === undefined || index === "") {
        return null;
    }
    const item = list[Number(index)];
    if (!item || typeof item !== "object") {
        return null;
    }
    return JSON.parse(JSON.stringify(item));
}

function journalOf(data) {
    return data.journal && typeof data.journal === "object" ? data.journal : {};
}

function journalIdValue(journal, type) {
    const found = (journal.journal_ids || []).find((item) => item && item.type === type);
    return found ? found.value || "" : "";
}

function collectionYear(data) {
    const found = (data.pub_dates || []).find(
        (item) => item && String(item.type || "") === "collection" && historyYear(item)
    );
    return found ? found.year : "";
}

function frontMarkedFromForm(root, marked) {
    let data = JSON.parse(JSON.stringify(marked || {}));
    const journalTitle = readControl(root, "journal_title");
    const abbrev = readControl(root, "abbrev_journal_title");
    const publisher = readControl(root, "publisher_name");
    const publisherId = readControl(root, "journal_publisher_id");
    const nlmTitle = readControl(root, "journal_nlm_ta");
    const journal = {};
    if (journalTitle) {
        journal.journal_title = journalTitle;
    }
    if (abbrev) {
        journal.abbrev_journal_title = abbrev;
    }
    if (publisher) {
        journal.publisher_name = publisher;
    }
    const journalIds = [];
    if (publisherId) {
        journalIds.push({ type: "publisher-id", value: publisherId });
    }
    if (nlmTitle) {
        journalIds.push({ type: "nlm-ta", value: nlmTitle });
    }
    if (journalIds.length) {
        journal.journal_ids = journalIds;
    }
    const issns = [];
    root.querySelectorAll("[data-issn-row]").forEach((row) => {
        const value = readControl(row, "issn");
        if (!value) {
            return;
        }
        issns.push({
            pub_type: readControl(row, "issn_type") || "epub",
            value,
        });
    });
    if (issns.length) {
        journal.issns = issns;
    }
    if (Object.keys(journal).length) {
        data.journal = journal;
    } else {
        delete data.journal;
    }

    ["volume", "issue", "elocation_id", "fpage", "lpage"].forEach((key) => {
        const value = readControl(root, key);
        if (value) {
            data[key] = value;
        } else {
            delete data[key];
        }
    });

    const categories = [];
    root.querySelectorAll("[data-subject-row]").forEach((row) => {
        const subject = readControl(row, "subject");
        if (!subject) {
            return;
        }
        categories.push({
            subj_group_type: readControl(row, "subj_group_type") || "heading",
            subject,
        });
    });
    if (categories.length) {
        data.categories = categories;
    } else {
        delete data.categories;
    }

    data = setMainTitle(data, readControl(root, "article_title"));
    const titles = (data.titles || []).filter(
        (item) => item && item.kind === "main" && String(item.text || "").trim()
    );
    const shortTitle = readControl(root, "short_title");
    if (shortTitle) {
        titles.push({ kind: "alt", text: shortTitle });
    }
    root.querySelectorAll("[data-translated-row]").forEach((row) => {
        const text = readControl(row, "translated_text");
        const language = readControl(row, "language");
        if (!text) {
            return;
        }
        titles.push({ kind: "translated", language, text });
    });
    data.titles = titles;
    data = setArticleDoi(data, readControl(root, "doi"));
    const articleIds = (data.article_ids || []).filter(
        (item) => item && item.pub_id_type === "doi" && String(item.value || "").trim()
    );
    root.querySelectorAll("[data-article-id-row]").forEach((row) => {
        const value = readControl(row, "article_id_value");
        if (!value) {
            return;
        }
        articleIds.push({
            pub_id_type: readControl(row, "pub_id_type") || "other",
            value,
        });
    });
    if (articleIds.length) {
        data.article_ids = articleIds;
    } else {
        delete data.article_ids;
    }

    data.authors = [];
    root.querySelectorAll("[data-author-row]").forEach((row) => {
        const author = clonedAt(marked.authors, row.dataset.sourceIndex) || {
            contrib_type: "author",
        };
        author.contrib_type = readControl(row, "contrib_type") || "author";
        author.surname = readControl(row, "surname");
        author.given_names = readControl(row, "given_names");
        const orcid = readControl(row, "orcid");
        if (orcid) {
            author.orcid = orcid;
        } else {
            delete author.orcid;
        }
        const collab = readControl(row, "collab");
        if (collab) {
            author.collab = collab;
        } else {
            delete author.collab;
        }
        author.corresp = Boolean(readControl(row, "corresp"));
        const affiliations = splitList(readControl(row, "affiliation_ids"), /[,;]/);
        if (affiliations.length) {
            author.affiliations = affiliations;
        } else {
            delete author.affiliations;
        }
        const roles = splitList(readControl(row, "roles"), ";");
        if (roles.length) {
            author.roles = roles;
        } else {
            delete author.roles;
        }
        data.authors.push(author);
    });

    const affiliations = [];
    root.querySelectorAll("[data-affiliation-row]").forEach((row) => {
        const item = clonedAt(marked.affiliations, row.dataset.sourceIndex) || {};
        [
            "id",
            "label",
            "orgname",
            "orgdiv1",
            "orgdiv2",
            "city",
            "state",
            "postal_code",
            "country",
            "email",
        ].forEach(
            (key) => {
                const value = readControl(row, key);
                if (value) {
                    item[key] = value;
                } else {
                    delete item[key];
                }
            }
        );
        const original = readControl(row, "original");
        if (original) {
            item.original = original;
        } else {
            delete item.original;
        }
        if (!item.id && !item.orgname && !item.original) {
            return;
        }
        affiliations.push(item);
    });
    if (affiliations.length) {
        data.affiliations = affiliations;
    } else {
        delete data.affiliations;
    }

    const notes = {};
    const correspLabel = readControl(root, "corresp_label");
    const correspEmail = readControl(root, "corresp_email");
    const correspText = readControl(root, "corresp_text");
    if (correspLabel || correspEmail) {
        notes.corresp = { label: correspLabel, email: correspEmail };
    } else if (correspText) {
        notes.corresp = correspText;
    }
    const fns = [];
    root.querySelectorAll("[data-note-row]").forEach((row) => {
        const fnType = readControl(row, "fn_type");
        const label = readControl(row, "label");
        const text = readControl(row, "text");
        if (!label && !text) {
            return;
        }
        const item = {};
        if (fnType) {
            item.fn_type = fnType;
        }
        if (label) {
            item.label = label;
        }
        if (text) {
            item.text = text;
        }
        fns.push(item);
    });
    if (fns.length) {
        notes.fns = fns;
    }
    if (Object.keys(notes).length) {
        data.author_notes = notes;
    } else {
        delete data.author_notes;
    }

    data.abstracts = [];
    root.querySelectorAll("[data-abstract-row]").forEach((row) => {
        const item = clonedAt(marked.abstracts, row.dataset.sourceIndex) || {};
        item.kind = readControl(row, "kind") || "main";
        item.language = readControl(row, "language");
        item.title = readControl(row, "title") || defaultAbstractTitle();
        item.text = readControl(row, "text");
        data.abstracts.push(item);
    });

    data.keywords = [];
    root.querySelectorAll("[data-keyword-row]").forEach((row) => {
        data.keywords.push({
            language: readControl(row, "language"),
            title: readControl(row, "title") || defaultKeywordsTitle(),
            keywords: splitList(readControl(row, "items"), ","),
        });
    });

    data.history = [];
    root.querySelectorAll("[data-history-row]").forEach((row) => {
        const type = readControl(row, "type");
        const day = readControl(row, "day");
        const month = readControl(row, "month");
        const year = readControl(row, "year");
        if (!type || !year) {
            return;
        }
        const item = { type, year };
        if (day) {
            item.day = day;
        }
        if (month) {
            item.month = month;
        }
        data.history.push(item);
    });
    if (!data.history.length) {
        delete data.history;
    }
    const published = (data.history || []).find((item) => item.type === "pub");
    const pubDates = [];
    const collection = readControl(root, "collection_year");
    if (collection) {
        pubDates.push({ type: "collection", year: collection });
    }
    if (published && published.day && published.month && published.year) {
        pubDates.push({
            type: "pub",
            day: published.day,
            month: published.month,
            year: published.year,
        });
    }
    if (pubDates.length) {
        data.pub_dates = pubDates;
    } else {
        delete data.pub_dates;
    }

    const awards = [];
    root.querySelectorAll("[data-funding-row]").forEach((row) => {
        const fundingSource = readControl(row, "funding_source");
        const awardId = readControl(row, "award_id");
        if (!fundingSource && !awardId) {
            return;
        }
        const award = {};
        if (fundingSource) {
            award.funding_source = fundingSource;
        }
        if (awardId) {
            award.award_id = awardId;
        }
        awards.push(award);
    });
    const fundingStatement = readControl(root, "funding_statement");
    if (fundingStatement || awards.length) {
        data.funding = { funding_statement: fundingStatement, awards };
    } else {
        delete data.funding;
    }

    const permissions = {};
    ["copyright_statement", "copyright_year", "copyright_holder"].forEach((key) => {
        const value = readControl(root, key);
        if (value) {
            permissions[key] = value;
        }
    });
    if (Object.keys(permissions).length) {
        data.permissions = permissions;
    } else {
        delete data.permissions;
    }

    const counts = {
        fig_count: (root.querySelector('[data-field="fig_count"]')?.value || "").trim(),
        table_count: (root.querySelector('[data-field="table_count"]')?.value || "").trim(),
        equation_count: (root.querySelector('[data-field="equation_count"]')?.value || "").trim(),
        ref_count: (root.querySelector('[data-field="ref_count"]')?.value || "").trim(),
    };
    if (Object.values(counts).some(Boolean)) {
        data.counts = counts;
    } else {
        delete data.counts;
    }

    return data;
}

function coreItemFor(coreInfos, field, value) {
    const items = (coreInfos && coreInfos.items) || [];
    return items.find((item) => {
        if (!item || item.field !== field) {
            return false;
        }
        if (value === null) {
            return true;
        }
        return String(item.value || "") === String(value || "");
    });
}

function prependCoreNote(wrap, item) {
    if (!wrap || !item) {
        return;
    }
    const note = document.createElement("p");
    note.className = item.ok
        ? "manuscript-core-note is-ok"
        : "manuscript-core-note is-missing";
    const text = document.createElement("span");
    text.textContent = item.ok
        ? manuscriptT("coreFound", "Found in the SciELO database.")
        : manuscriptT("coreMissing", "Not found in the SciELO database.");
    const help = document.createElement("span");
    help.className = "manuscript-core-help";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "manuscript-core-help-button";
    button.textContent = "?";
    const tip = manuscriptT(
        "coreDataHelp",
        "If you believe this data exists in SciELO, get in touch so we can check."
    );
    button.setAttribute("aria-label", tip);
    const tooltip = document.createElement("span");
    tooltip.className = "manuscript-core-help-tip";
    tooltip.setAttribute("role", "tooltip");
    tooltip.textContent = tip;
    help.appendChild(button);
    help.appendChild(tooltip);
    note.appendChild(text);
    note.appendChild(help);
    wrap.insertBefore(note, wrap.firstChild);
}

function renderFrontEditor(container, marked, coreInfos) {
    const data = marked || {};
    const journal = journalOf(data);
    container.innerHTML = "";

    appendField(
        container,
        "journalTitle",
        "Journal title",
        "journal_title",
        journal.journal_title || ""
    );
    appendField(
        container,
        "journalId",
        "Journal id",
        "journal_publisher_id",
        journalIdValue(journal, "publisher-id")
    );
    appendField(
        container,
        "nlmTitle",
        "NLM title",
        "journal_nlm_ta",
        journalIdValue(journal, "nlm-ta")
    );
    appendField(
        container,
        "abbrevJournalTitle",
        "Abbreviated journal title",
        "abbrev_journal_title",
        journal.abbrev_journal_title || ""
    );
    const issnList = document.createElement("div");
    issnList.dataset.issnList = "1";
    const issns = journal.issns && journal.issns.length ? journal.issns : [{ pub_type: "epub", value: "" }];
    issns.forEach((item) => {
        issnList.appendChild(
            createIssnRow(item, coreItemFor(coreInfos, "issn", item.value || ""))
        );
    });
    container.appendChild(issnList);
    const addIssn = document.createElement("button");
    addIssn.type = "button";
    addIssn.className = "btn btn-sm btn-secondary manuscript-field";
    addIssn.textContent = manuscriptT("addIssn", "Add ISSN");
    addIssn.addEventListener("click", () => {
        issnList.appendChild(createIssnRow({ pub_type: "epub", value: "" }));
    });
    container.appendChild(addIssn);
    appendField(container, "publisher", "Publisher", "publisher_name", journal.publisher_name || "");

    const fascicle = document.createElement("div");
    fascicle.className = "manuscript-field-grid";
    const volumeWrap = appendField(fascicle, "volume", "Volume", "volume", data.volume || "");
    const issueWrap = appendField(fascicle, "issue", "Issue", "issue", data.issue || "");
    const issueCore = coreItemFor(coreInfos, "issue", null);
    prependCoreNote(volumeWrap, issueCore);
    prependCoreNote(issueWrap, issueCore);
    appendField(fascicle, "elocationId", "Elocation id", "elocation_id", data.elocation_id || "");
    appendField(fascicle, "firstPage", "First page", "fpage", data.fpage || "");
    appendField(fascicle, "lastPage", "Last page", "lpage", data.lpage || "");
    appendField(
        fascicle,
        "collectionYear",
        "Collection year",
        "collection_year",
        collectionYear(data)
    );
    container.appendChild(fascicle);

    const subjectList = document.createElement("div");
    subjectList.dataset.subjectList = "1";
    const categories =
        data.categories && data.categories.length
            ? data.categories
            : [{ subj_group_type: "heading", subject: "" }];
    categories.forEach((item) => subjectList.appendChild(createSubjectRow(item)));
    container.appendChild(subjectList);
    const addSection = document.createElement("button");
    addSection.type = "button";
    addSection.className = "btn btn-sm btn-secondary manuscript-field";
    addSection.textContent = manuscriptT("addSection", "Add section");
    addSection.addEventListener("click", () => {
        subjectList.appendChild(createSubjectRow({ subj_group_type: "heading", subject: "" }));
    });
    container.appendChild(addSection);

    appendField(container, "articleTitle", "Article title", "article_title", mainTitle(data), {
        rich: true,
    });
    const alt = (data.titles || []).find((item) => item && item.kind === "alt");
    appendField(container, "shortTitle", "Short title", "short_title", alt ? alt.text || "" : "", {
        rich: true,
    });

    const translatedList = document.createElement("div");
    translatedList.dataset.translatedList = "1";
    const translated = (data.titles || []).filter((item) => item && item.kind === "translated");
    (translated.length ? translated : [{ language: "", text: "" }]).forEach((item) => {
        translatedList.appendChild(createTranslatedRow(item));
    });
    container.appendChild(translatedList);
    const addTranslated = document.createElement("button");
    addTranslated.type = "button";
    addTranslated.className = "btn btn-sm btn-secondary manuscript-field";
    addTranslated.textContent = manuscriptT("addTranslatedTitle", "Add translated title");
    addTranslated.addEventListener("click", () => {
        translatedList.appendChild(createTranslatedRow({ language: "", text: "" }));
    });
    container.appendChild(addTranslated);

    appendField(container, "doi", "DOI", "doi", articleDoi(data));

    const articleIdCollapse = createFrontCollapse("articleIdsLabel");
    const articleIdList = document.createElement("div");
    articleIdList.dataset.articleIdList = "1";
    const otherIds = (data.article_ids || []).filter((item) => item && item.pub_id_type !== "doi");
    (otherIds.length ? otherIds : [{ pub_id_type: "other", value: "" }]).forEach((item) => {
        articleIdList.appendChild(createArticleIdRow(item));
    });
    articleIdCollapse.body.appendChild(articleIdList);
    const addArticleId = document.createElement("button");
    addArticleId.type = "button";
    addArticleId.className = "btn btn-sm btn-secondary";
    addArticleId.textContent = manuscriptT("addArticleId", "Add identifier");
    addArticleId.addEventListener("click", () => {
        articleIdList.appendChild(createArticleIdRow({ pub_id_type: "other", value: "" }));
        updateArticleIdsLabel(articleIdCollapse.wrap);
    });
    articleIdCollapse.body.appendChild(addArticleId);
    updateArticleIdsLabel(articleIdCollapse.wrap);
    container.appendChild(articleIdCollapse.wrap);

    const authorsCollapse = createFrontCollapse("authorsLabel");
    const authorsWrap = authorsCollapse.wrap;
    const authorsList = document.createElement("div");
    authorsList.dataset.authorsList = "1";
    (data.authors || [{ surname: "", given_names: "" }]).forEach((author, index) => {
        authorsList.appendChild(createAuthorRow(author, index));
    });
    authorsCollapse.body.appendChild(authorsList);
    const addAuthor = document.createElement("button");
    addAuthor.type = "button";
    addAuthor.className = "btn btn-sm btn-secondary";
    addAuthor.textContent = manuscriptT("addAuthor", "Add author");
    addAuthor.addEventListener("click", () => {
        authorsList.appendChild(createAuthorRow({ surname: "", given_names: "" }));
        updateAuthorsLabel(authorsWrap);
    });
    authorsCollapse.body.appendChild(addAuthor);
    updateAuthorsLabel(authorsWrap);
    container.appendChild(authorsWrap);

    const affiliationCollapse = createFrontCollapse("affiliationsLabel");
    const affiliationList = document.createElement("div");
    affiliationList.dataset.affiliationList = "1";
    const affiliationItems =
        data.affiliations && data.affiliations.length ? data.affiliations : [{}];
    affiliationItems.forEach((item, index) => {
        affiliationList.appendChild(createAffiliationRow(item, data.affiliations ? index : ""));
    });
    affiliationCollapse.body.appendChild(affiliationList);
    const addAffiliation = document.createElement("button");
    addAffiliation.type = "button";
    addAffiliation.className = "btn btn-sm btn-secondary";
    addAffiliation.textContent = manuscriptT("addAffiliation", "Add affiliation");
    addAffiliation.addEventListener("click", () => {
        affiliationList.appendChild(createAffiliationRow({}, ""));
        updateAffiliationsLabel(affiliationCollapse.wrap);
    });
    affiliationCollapse.body.appendChild(addAffiliation);
    updateAffiliationsLabel(affiliationCollapse.wrap);
    container.appendChild(affiliationCollapse.wrap);

    const notesCollapse = createFrontCollapse("notesLabel");
    const corresp = data.author_notes && data.author_notes.corresp;
    const correspObject = corresp && typeof corresp === "object" ? corresp : {};
    appendField(
        notesCollapse.body,
        "correspondenceLabel",
        "Correspondence label",
        "corresp_label",
        correspObject.label || ""
    );
    appendField(
        notesCollapse.body,
        "email",
        "Email",
        "corresp_email",
        correspObject.email || ""
    );
    appendField(
        notesCollapse.body,
        "correspondenceText",
        "Correspondence",
        "corresp_text",
        typeof corresp === "string" ? corresp : "",
        { area: true, rows: 2 }
    );
    const noteList = document.createElement("div");
    noteList.dataset.noteList = "1";
    const fns =
        data.author_notes && data.author_notes.fns && data.author_notes.fns.length
            ? data.author_notes.fns
            : [{}];
    fns.forEach((item) => noteList.appendChild(createNoteRow(item)));
    notesCollapse.body.appendChild(noteList);
    const addNote = document.createElement("button");
    addNote.type = "button";
    addNote.className = "btn btn-sm btn-secondary";
    addNote.textContent = manuscriptT("addNote", "Add note");
    addNote.addEventListener("click", () => {
        noteList.appendChild(createNoteRow({}));
        updateNotesLabel(notesCollapse.wrap);
    });
    notesCollapse.body.appendChild(addNote);
    updateNotesLabel(notesCollapse.wrap);
    container.appendChild(notesCollapse.wrap);

    const abstractsCollapse = createFrontCollapse("abstractsLabel");
    const abstractsWrap = abstractsCollapse.wrap;
    const abstractsList = document.createElement("div");
    abstractsList.dataset.abstractsList = "1";
    (data.abstracts || [{ language: "en", title: defaultAbstractTitle(), text: "" }]).forEach(
        (abstract, index) => {
            abstractsList.appendChild(createAbstractRow(abstract, data.abstracts ? index : ""));
        }
    );
    abstractsCollapse.body.appendChild(abstractsList);
    const addAbstract = document.createElement("button");
    addAbstract.type = "button";
    addAbstract.className = "btn btn-sm btn-secondary";
    addAbstract.textContent = manuscriptT("addAbstract", "Add abstract");
    addAbstract.addEventListener("click", () => {
        abstractsList.appendChild(
            createAbstractRow({ language: "", title: defaultAbstractTitle(), text: "", kind: "main" }, "")
        );
        updateAbstractsLabel(abstractsWrap);
    });
    abstractsCollapse.body.appendChild(addAbstract);
    updateAbstractsLabel(abstractsWrap);
    container.appendChild(abstractsWrap);

    const keywordsCollapse = createFrontCollapse("keywordsLabel");
    const keywordsWrap = keywordsCollapse.wrap;
    const keywordsList = document.createElement("div");
    keywordsList.dataset.keywordsList = "1";
    (data.keywords || [{ language: "en", title: defaultKeywordsTitle(), keywords: [] }]).forEach(
        (group) => {
            keywordsList.appendChild(createKeywordRow(group));
        }
    );
    keywordsCollapse.body.appendChild(keywordsList);
    keywordsList.addEventListener("input", (event) => {
        if (event.target.matches('[data-field="items"]')) {
            updateKeywordsLabel(keywordsWrap);
        }
    });
    const addKeywords = document.createElement("button");
    addKeywords.type = "button";
    addKeywords.className = "btn btn-sm btn-secondary";
    addKeywords.textContent = manuscriptT("addKeywordGroup", "Add keyword group");
    addKeywords.addEventListener("click", () => {
        keywordsList.appendChild(
            createKeywordRow({ language: "", title: defaultKeywordsTitle(), keywords: [] })
        );
        updateKeywordsLabel(keywordsWrap);
    });
    keywordsCollapse.body.appendChild(addKeywords);
    updateKeywordsLabel(keywordsWrap);
    container.appendChild(keywordsWrap);

    const historyCollapse = createFrontCollapse("historyLabel");
    const historyWrap = historyCollapse.wrap;
    const historyList = document.createElement("div");
    historyList.dataset.historyList = "1";
    const fromMarked = historyItemsFromMarked(data);
    const historyItems = fromMarked.length
        ? fromMarked
        : [
              { type: "received", day: "", month: "", year: "" },
              { type: "accepted", day: "", month: "", year: "" },
          ];
    historyItems.forEach((item) => {
        historyList.appendChild(createHistoryRow(item));
    });
    historyCollapse.body.appendChild(historyList);
    const addHistory = document.createElement("button");
    addHistory.type = "button";
    addHistory.className = "btn btn-sm btn-secondary";
    addHistory.textContent = manuscriptT("addHistoryDate", "Add date");
    addHistory.addEventListener("click", () => {
        historyList.appendChild(createHistoryRow({ type: "accepted", day: "", month: "", year: "" }));
        updateHistoryLabel(historyWrap);
    });
    historyCollapse.body.appendChild(addHistory);
    historyList.addEventListener("input", () => updateHistoryLabel(historyWrap));
    historyList.addEventListener("change", () => updateHistoryLabel(historyWrap));
    updateHistoryLabel(historyWrap);
    container.appendChild(historyWrap);

    const fundingCollapse = createFrontCollapse("fundingLabel");
    appendField(
        fundingCollapse.body,
        "fundingStatement",
        "Funding statement",
        "funding_statement",
        (data.funding && data.funding.funding_statement) || "",
        { area: true, rows: 4 }
    );
    const fundingList = document.createElement("div");
    fundingList.dataset.fundingList = "1";
    const awards =
        data.funding && data.funding.awards && data.funding.awards.length ? data.funding.awards : [{}];
    awards.forEach((item) => fundingList.appendChild(createFundingRow(item)));
    fundingCollapse.body.appendChild(fundingList);
    const addFunding = document.createElement("button");
    addFunding.type = "button";
    addFunding.className = "btn btn-sm btn-secondary";
    addFunding.textContent = manuscriptT("addFundingSource", "Add funding source");
    addFunding.addEventListener("click", () => {
        fundingList.appendChild(createFundingRow({}));
        updateFundingLabel(fundingCollapse.wrap);
    });
    fundingCollapse.body.appendChild(addFunding);
    updateFundingLabel(fundingCollapse.wrap);
    container.appendChild(fundingCollapse.wrap);

    const permissionsCollapse = createFrontCollapse("permissionsLabel");
    const permissions = data.permissions && typeof data.permissions === "object" ? data.permissions : {};
    appendField(
        permissionsCollapse.body,
        "copyrightStatement",
        "Copyright statement",
        "copyright_statement",
        permissions.copyright_statement || "",
        { area: true, rows: 2 }
    );
    appendField(
        permissionsCollapse.body,
        "copyrightYear",
        "Copyright year",
        "copyright_year",
        permissions.copyright_year || ""
    );
    appendField(
        permissionsCollapse.body,
        "copyrightHolder",
        "Copyright holder",
        "copyright_holder",
        permissions.copyright_holder || ""
    );
    const permissionsLabel = permissionsCollapse.wrap.querySelector("[data-permissions-label]");
    if (permissionsLabel) {
        permissionsLabel.textContent = manuscriptT("permissions", "Permissions");
    }
    container.appendChild(permissionsCollapse.wrap);

    const countsCollapse = createFrontCollapse("countsLabel");
    const countsWrap = countsCollapse.wrap;
    const counts = data.counts || {};
    appendField(countsCollapse.body, "figCount", "Figures", "fig_count", counts.fig_count || "");
    appendField(countsCollapse.body, "tableCount", "Tables", "table_count", counts.table_count || "");
    appendField(
        countsCollapse.body,
        "equationCount",
        "Equations",
        "equation_count",
        counts.equation_count || ""
    );
    appendField(countsCollapse.body, "refCount", "References", "ref_count", counts.ref_count || "");
    const countsLabel = countsWrap.querySelector("[data-counts-label]");
    if (countsLabel) {
        countsLabel.textContent = manuscriptT("counts", "Counts");
    }
    container.appendChild(countsWrap);
}

function updateArticleIdsLabel(wrap) {
    const label = wrap.querySelector("[data-article-ids-label]");
    const list = wrap.querySelector("[data-article-id-list]");
    if (!label || !list) {
        return;
    }
    let total = 0;
    list.querySelectorAll("[data-article-id-row]").forEach((row) => {
        if (readControl(row, "article_id_value")) {
            total += 1;
        }
    });
    label.textContent = countedLabelText("articleIds", "Other identifiers", total);
}

function updateAffiliationsLabel(wrap) {
    const label = wrap.querySelector("[data-affiliations-label]");
    const list = wrap.querySelector("[data-affiliation-list]");
    if (!label || !list) {
        return;
    }
    label.textContent = countedLabelText(
        "affiliations",
        "Affiliations",
        list.querySelectorAll("[data-affiliation-row]").length
    );
}

function updateNotesLabel(wrap) {
    const label = wrap.querySelector("[data-notes-label]");
    const list = wrap.querySelector("[data-note-list]");
    if (!label || !list) {
        return;
    }
    let total = 0;
    if (readControl(wrap, "corresp_email") || readControl(wrap, "corresp_text")) {
        total += 1;
    }
    list.querySelectorAll("[data-note-row]").forEach((row) => {
        if (readControl(row, "text") || readControl(row, "label")) {
            total += 1;
        }
    });
    label.textContent = countedLabelText("authorNotes", "Author notes", total);
}

function updateFundingLabel(wrap) {
    const label = wrap.querySelector("[data-funding-label]");
    const list = wrap.querySelector("[data-funding-list]");
    if (!label || !list) {
        return;
    }
    let total = 0;
    list.querySelectorAll("[data-funding-row]").forEach((row) => {
        if (readControl(row, "funding_source") || readControl(row, "award_id")) {
            total += 1;
        }
    });
    label.textContent = countedLabelText("funding", "Funding", total);
}

function issnTypeChoices() {
    return [
        ["epub", manuscriptT("electronicIssn", "Electronic")],
        ["ppub", manuscriptT("printIssn", "Print")],
    ];
}

function createIssnRow(item, coreItem) {
    const row = document.createElement("div");
    row.className = "manuscript-field-grid";
    row.dataset.issnRow = "1";
    const issnWrap = appendField(row, "issn", "ISSN", "issn", item.value || "");
    prependCoreNote(issnWrap, coreItem);
    appendField(row, "issnType", "ISSN type", "issn_type", item.pub_type || "epub", {
        choices: issnTypeChoices(),
    });
    return row;
}

function createSubjectRow(item) {
    const row = document.createElement("div");
    row.className = "manuscript-field-grid";
    row.dataset.subjectRow = "1";
    appendField(row, "section", "Section", "subject", item.subject || "");
    appendField(row, "kind", "Kind", "subj_group_type", item.subj_group_type || "heading");
    return row;
}

function createTranslatedRow(item) {
    const row = document.createElement("div");
    row.className = "card manuscript-section-card";
    row.dataset.translatedRow = "1";
    const body = document.createElement("div");
    body.className = "card-body";
    appendField(body, "language", "Language", "language", item.language || "");
    appendField(body, "translatedTitle", "Translated title", "translated_text", item.text || "", {
        rich: true,
    });
    row.appendChild(body);
    return row;
}

function createArticleIdRow(item) {
    const row = document.createElement("div");
    row.className = "manuscript-field-grid";
    row.dataset.articleIdRow = "1";
    appendField(row, "idType", "Identifier type", "pub_id_type", item.pub_id_type || "other", {
        choices: [
            ["other", manuscriptT("otherNote", "Other")],
            ["publisher-id", manuscriptT("publisher", "Publisher")],
        ],
    });
    appendField(row, "articleIds", "Other identifiers", "article_id_value", item.value || "");
    return row;
}

function createAuthorRow(author, index) {
    const row = document.createElement("div");
    row.className = "card manuscript-section-card";
    row.dataset.authorRow = "1";
    if (index !== undefined && index !== "") {
        row.dataset.sourceIndex = String(index);
    }
    const body = document.createElement("div");
    body.className = "card-body";
    appendField(body, "contribType", "Contributor type", "contrib_type", author.contrib_type || "author", {
        choices: [
            ["author", manuscriptT("authors", "Authors")],
            ["editor", manuscriptT("associateEditor", "Associate editor")],
            ["translator", manuscriptT("translated", "Translated")],
            ["compiler", "compiler"],
            ["illustrator", "illustrator"],
            ["research-assistant", "research-assistant"],
            ["reviewer", "reviewer"],
        ],
    });
    appendField(body, "surname", "Surname", "surname", author.surname || "");
    appendField(body, "givenNames", "Given names", "given_names", author.given_names || "");
    appendField(body, "orcid", "ORCID", "orcid", author.orcid || "");
    appendField(
        body,
        "affiliationIds",
        "Affiliations",
        "affiliation_ids",
        (author.affiliations || []).join(", ")
    );
    appendField(body, "roles", "Roles", "roles", (author.roles || []).join("; "));
    appendField(body, "collab", "Institutional author", "collab", author.collab || "");
    appendField(body, "correspondingAuthor", "Corresponding author", "corresp", Boolean(author.corresp), {
        check: true,
    });
    row.appendChild(body);
    return row;
}

function createAffiliationRow(item, index) {
    const row = document.createElement("div");
    row.className = "card manuscript-section-card";
    row.dataset.affiliationRow = "1";
    if (index !== undefined && index !== "") {
        row.dataset.sourceIndex = String(index);
    }
    const body = document.createElement("div");
    body.className = "card-body";
    appendField(body, "affiliationId", "Affiliation id", "id", item.id || "");
    appendField(body, "label", "Label", "label", item.label || "");
    appendField(body, "institution", "Institution", "orgname", item.orgname || "");
    appendField(body, "department", "Department", "orgdiv1", item.orgdiv1 || "");
    appendField(body, "department", "Department", "orgdiv2", item.orgdiv2 || "");
    appendField(body, "city", "City", "city", item.city || "");
    appendField(body, "state", "State", "state", item.state || "");
    appendField(body, "postalCode", "Postal code", "postal_code", item.postal_code || "");
    appendField(body, "country", "Country", "country", item.country || "");
    appendField(body, "email", "Email", "email", item.email || "");
    appendField(body, "originalText", "Original text", "original", item.original || "", {
        area: true,
        rows: 2,
    });
    row.appendChild(body);
    return row;
}

function noteTypeChoices() {
    return [
        ["", ""],
        ["edited-by", manuscriptT("associateEditor", "Associate editor")],
        ["coi-statement", manuscriptT("conflictsOfInterest", "Conflicts of interest")],
        ["other", manuscriptT("otherNote", "Other")],
        ["financial-disclosure", manuscriptT("funding", "Funding")],
    ];
}

function createNoteRow(item) {
    const row = document.createElement("div");
    row.className = "card manuscript-section-card";
    row.dataset.noteRow = "1";
    const body = document.createElement("div");
    body.className = "card-body";
    appendField(body, "noteType", "Note type", "fn_type", item.fn_type || "", {
        choices: noteTypeChoices(),
    });
    appendField(body, "label", "Label", "label", item.label || "");
    appendField(body, "text", "Text", "text", item.text || "", { area: true, rows: 3 });
    row.appendChild(body);
    return row;
}

function createFundingRow(item) {
    const row = document.createElement("div");
    row.className = "manuscript-field-grid";
    row.dataset.fundingRow = "1";
    appendField(row, "fundingSource", "Funding source", "funding_source", item.funding_source || "");
    appendField(row, "awardId", "Award id", "award_id", item.award_id || "");
    return row;
}

function createHistoryRow(item) {
    const row = document.createElement("div");
    row.className = "card manuscript-section-card";
    row.dataset.historyRow = "1";
    const body = document.createElement("div");
    body.className = "card-body";
    appendField(body, "dateType", "Date type", "type", item.type || "received", {
        choices: [
            ["received", manuscriptT("received", "Received")],
            ["rev-request", manuscriptT("revisionRequested", "Revision requested")],
            ["rev-recd", manuscriptT("revised", "Revised")],
            ["accepted", manuscriptT("accepted", "Accepted")],
            ["pub", manuscriptT("published", "Published")],
        ],
    });
    appendField(body, "day", "Day", "day", item.day || "");
    appendField(body, "month", "Month", "month", item.month || "");
    appendField(body, "year", "Year", "year", item.year || "");
    row.appendChild(body);
    return row;
}

function createAbstractRow(abstract, index) {
    const row = document.createElement("div");
    row.className = "card manuscript-section-card";
    row.dataset.abstractRow = "1";
    if (index !== undefined && index !== "") {
        row.dataset.sourceIndex = String(index);
    }
    const body = document.createElement("div");
    body.className = "card-body";
    appendField(body, "kind", "Kind", "kind", abstract.kind || "main", {
        choices: [
            ["main", manuscriptT("mainText", "Main")],
            ["translated", manuscriptT("translated", "Translated")],
        ],
    });
    appendField(body, "language", "Language", "language", abstract.language || "");
    appendField(body, "title", "Title", "title", abstract.title || defaultAbstractTitle());
    appendField(body, "text", "Text", "text", abstract.text || "", { rich: true });
    row.appendChild(body);
    return row;
}

function createKeywordRow(group) {
    const row = document.createElement("div");
    row.className = "card manuscript-section-card";
    row.dataset.keywordRow = "1";
    const body = document.createElement("div");
    body.className = "card-body";
    appendField(body, "language", "Language", "language", group.language || "");
    appendField(
        body,
        "keywordGroupTitle",
        "Group title",
        "title",
        group.title || defaultKeywordsTitle()
    );
    appendField(
        body,
        "keywordsCommaSeparated",
        "Keywords (comma separated)",
        "items",
        (group.keywords || []).join(", ")
    );
    row.appendChild(body);
    return row;
}

function escapeText(value) {
    return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;");
}

document.addEventListener("DOMContentLoaded", () => {
    const config = window.manuscriptEditorConfig;
    if (!config || config.step !== "front") {
        return;
    }
    const container = document.getElementById("front-wysiwyg-editor");
    if (!container) {
        return;
    }
    renderFrontEditor(container, config.marked || {}, config.coreInfos || {});

    const saveButton = document.getElementById("front-save-draft");
    if (!saveButton) {
        return;
    }
    saveButton.addEventListener("click", async () => {
        const marked = frontMarkedFromForm(container, config.marked);
        try {
            await window.manuscriptSaveJson(config.saveUrl, { marked }, config.csrfToken);
            config.marked = marked;
            await window.manuscriptRefreshPreview(config.previewUrl);
            window.manuscriptToast(manuscriptT("frontDraftSaved", "Front draft saved"));
        } catch (error) {
            window.manuscriptToast(error.message);
        }
    });
});
