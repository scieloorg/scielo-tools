(function () {
    function readJson(id) {
        var node = document.getElementById(id);
        if (!node) {
            return null;
        }
        try {
            return JSON.parse(node.textContent);
        } catch (err) {
            return null;
        }
    }

    function languageFromName(name, codes) {
        var stem = String(name || "").replace(/\.[^.]+$/i, "");
        var match = stem.match(/(?:^|[-_.])(pt|en|es)$/i);
        if (!match) {
            return "";
        }
        var code = match[1].toLowerCase();
        return codes.indexOf(code) >= 0 ? code : "";
    }

    function initTranslations() {
        var dialog = document.getElementById("translation-add-dialog");
        var opener = document.querySelector("[data-translation-add]");
        var form = document.getElementById("manuscript-translation-upload-form");
        if (!dialog || !opener || !form || !window.jQuery || !window.jQuery.fn.fileupload) {
            return;
        }
        var $ = window.jQuery;
        var i18n = readJson("translation-i18n") || {};
        var languages = readJson("translation-languages") || [];
        var queueNode = document.getElementById("translation-upload-queue");
        var dropNode = dialog.querySelector("[data-translation-drop]");
        var sendButton = form.querySelector("[data-translation-send]");
        var defaultSelect = document.getElementById("id_translation_language");
        var overall = document.getElementById("translation-overall-progress");
        var overallBar = overall ? overall.querySelector(".bar") : null;
        var csrfInput = form.querySelector("input[name='csrfmiddlewaretoken']");
        var csrfToken = csrfInput ? csrfInput.value : "";
        var queue = [];
        var batch = [];
        var uploading = false;
        var batchTotal = 0;
        var batchDone = 0;
        var batchFailed = false;
        var lastStepUrl = "";

        opener.addEventListener("click", function () {
            dialog.showModal();
        });

        function languageCodes() {
            return languages.map(function (language) {
                return language.code;
            });
        }

        function takenCodes(exceptSelect) {
            var taken = {};
            queue.forEach(function (item) {
                if (item.select !== exceptSelect && item.select.value) {
                    taken[item.select.value] = true;
                }
            });
            return taken;
        }

        function syncLanguageOptions() {
            queue.forEach(function (item) {
                var taken = takenCodes(item.select);
                Array.prototype.forEach.call(item.select.options, function (option) {
                    if (!option.value) {
                        return;
                    }
                    option.disabled = !!taken[option.value];
                });
            });
        }

        function refreshSendButton() {
            if (sendButton) {
                sendButton.hidden = queue.length === 0 || uploading;
            }
        }

        function setOverall(percent) {
            if (!overall || !overallBar) {
                return;
            }
            overall.hidden = false;
            overallBar.style.width = percent + "%";
            overallBar.textContent = percent + "%";
        }

        function removeLanguage(code) {
            languages = languages.filter(function (language) {
                return language.code !== code;
            });
            dialog.querySelectorAll("[data-language-select]").forEach(function (select) {
                var option = select.querySelector('option[value="' + code + '"]');
                if (!option) {
                    return;
                }
                if (select.value === code) {
                    select.value = "";
                }
                option.remove();
            });
        }

        function dropFromQueue(item) {
            if (!item) {
                return;
            }
            var index = queue.indexOf(item);
            if (index >= 0) {
                queue.splice(index, 1);
            }
        }

        function finishBatchItem() {
            batchDone += 1;
            if (batchTotal) {
                setOverall(Math.round((batchDone / batchTotal) * 100));
            }
            uploadNext();
        }

        function uploadNext() {
            if (!batch.length) {
                uploading = false;
                refreshSendButton();
                if (!batchFailed && lastStepUrl) {
                    window.location = lastStepUrl;
                }
                return;
            }
            var item = batch.shift();
            if (queue.indexOf(item) < 0) {
                finishBatchItem();
                return;
            }
            var language = item.select.value;
            if (!language) {
                item.error.textContent =
                    i18n.chooseLanguage || "Escolha o idioma antes de enviar.";
                item.error.hidden = false;
                batchFailed = true;
                finishBatchItem();
                return;
            }
            item.error.hidden = true;
            item.data.formData = [
                { name: "csrfmiddlewaretoken", value: csrfToken },
                { name: "language", value: language },
            ];
            item.data.submit();
        }

        $(form).fileupload({
            dataType: "json",
            paramName: "file",
            singleFileUploads: true,
            sequentialUploads: true,
            dropZone: dropNode ? $(dropNode) : $(form),
            add: function (e, data) {
                var file = data.files && data.files[0];
                if (!file || !queueNode) {
                    return;
                }
                var taken = takenCodes(null);
                var guessed = languageFromName(file.name, languageCodes());
                var selected = "";
                if (guessed && !taken[guessed]) {
                    selected = guessed;
                } else if (
                    defaultSelect &&
                    defaultSelect.value &&
                    !taken[defaultSelect.value]
                ) {
                    selected = defaultSelect.value;
                }
                var li = document.createElement("li");
                li.className = "manuscript-translation-queue__item";
                var name = document.createElement("strong");
                name.className = "manuscript-translation-queue__name";
                name.textContent = file.name;
                var select = document.createElement("select");
                select.setAttribute("data-language-select", "");
                var blank = document.createElement("option");
                blank.value = "";
                blank.textContent = "—";
                select.appendChild(blank);
                languages.forEach(function (language) {
                    var option = document.createElement("option");
                    option.value = language.code;
                    option.textContent = language.label;
                    if (language.code === selected) {
                        option.selected = true;
                    }
                    select.appendChild(option);
                });
                var status = document.createElement("span");
                status.className = "upload-list__status";
                var remove = document.createElement("button");
                remove.type = "button";
                remove.className = "button button-small button-secondary";
                remove.textContent = "×";
                var error = document.createElement("p");
                error.className = "status-msg failure";
                error.setAttribute("data-queue-error", "");
                error.hidden = true;
                li.appendChild(name);
                li.appendChild(select);
                li.appendChild(status);
                li.appendChild(remove);
                li.appendChild(error);
                queueNode.appendChild(li);
                var item = {
                    data: data,
                    item: li,
                    select: select,
                    status: status,
                    error: error,
                };
                queue.push(item);
                select.addEventListener("change", function () {
                    item.error.hidden = true;
                    syncLanguageOptions();
                });
                remove.addEventListener("click", function () {
                    if (uploading) {
                        return;
                    }
                    var index = queue.indexOf(item);
                    if (index >= 0) {
                        queue.splice(index, 1);
                    }
                    li.remove();
                    syncLanguageOptions();
                    refreshSendButton();
                });
                data.context = item;
                syncLanguageOptions();
                refreshSendButton();
            },
            progress: function (e, data) {
                if (!data.context || !data.total) {
                    return;
                }
                var pct = parseInt((data.loaded / data.total) * 100, 10);
                data.context.status.textContent = " (" + pct + "%)";
            },
            done: function (e, data) {
                var response = data.result || {};
                var item = data.context;
                if (response.success) {
                    dropFromQueue(item);
                    if (item) {
                        item.item.remove();
                    }
                    if (response.language) {
                        removeLanguage(response.language);
                    }
                    if (response.step_url) {
                        lastStepUrl = response.step_url;
                    }
                } else if (item) {
                    dropFromQueue(item);
                    batchFailed = true;
                    item.item.classList.add("upload-failure");
                    item.error.textContent =
                        response.error_message || i18n.uploadFailed || "Upload failed";
                    item.error.hidden = false;
                }
                finishBatchItem();
            },
            fail: function (e, data) {
                var item = data.context;
                var message = i18n.uploadFailed || "Upload failed";
                if (
                    data.jqXHR &&
                    data.jqXHR.responseJSON &&
                    data.jqXHR.responseJSON.error_message
                ) {
                    message = data.jqXHR.responseJSON.error_message;
                }
                batchFailed = true;
                if (item) {
                    dropFromQueue(item);
                    item.item.classList.add("upload-failure");
                    item.error.textContent = message;
                    item.error.hidden = false;
                }
                finishBatchItem();
            },
        });

        form.addEventListener("submit", function (event) {
            event.preventDefault();
            if (uploading || !queue.length) {
                return;
            }
            uploading = true;
            batch = queue.slice();
            batchTotal = batch.length;
            batchDone = 0;
            batchFailed = false;
            lastStepUrl = "";
            setOverall(0);
            refreshSendButton();
            uploadNext();
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initTranslations);
    } else {
        initTranslations();
    }
})();
