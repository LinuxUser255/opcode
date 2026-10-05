/* Opcode front-end: copy buttons, filter auto-submit, search focus and
   caret placement. No framework, no build step. */

(function () {
  "use strict";

  /* ---------- copy buttons on code blocks ---------- */

  /**
   * Extract the code text from a highlighted block.
   * Pygments' table layout puts line numbers in their own <pre>, which
   * must not be copied, so the code cell is preferred when present.
   */
  function codeText(block) {
    var cell = block.querySelector("td.code pre");
    if (cell) {
      return cell.innerText;
    }
    var pre = block.querySelector("pre");
    return pre ? pre.innerText : "";
  }

  /** Copy via the async clipboard API, falling back to a hidden textarea
   *  for non-secure origins (e.g. served over plain HTTP on a LAN). */
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      var ok = false;
      try {
        ok = document.execCommand("copy");
      } catch (err) {
        ok = false;
      }
      document.body.removeChild(area);
      if (ok) {
        resolve();
      } else {
        reject(new Error("copy unavailable"));
      }
    });
  }

  /**
   * Show transient feedback on the button.
   * The button holds two inline SVGs and CSS picks between them, so this
   * only toggles a class and updates the accessible label — rewriting
   * textContent would destroy the icons.
   */
  function flash(button, label, cls) {
    if (cls) {
      button.classList.add(cls);
    }
    button.setAttribute("aria-label", label);
    window.setTimeout(function () {
      button.classList.remove("copied");
      button.setAttribute("aria-label", "Copy code");
    }, 1200);
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest(".copy-btn");
    if (!button) {
      return;
    }
    var block = button.closest(".code-block");
    if (!block) {
      return;
    }
    event.preventDefault();
    copyText(codeText(block)).then(
      function () {
        flash(button, "Copied", "copied");
      },
      function () {
        flash(button, "Copy failed — select and press Ctrl/Cmd+C", null);
      }
    );
  });

  /* ---------- filters submit on change ---------- */

  document.addEventListener("change", function (event) {
    var select = event.target;
    if (!select.matches || !select.matches("select[data-autosubmit]")) {
      return;
    }
    if (select.form) {
      select.form.submit();
    }
  });

  /* ---------- a prefilled search keeps the caret at the end ---------- */

  /**
   * Put the text entry cursor after the last character.
   *
   * Selection APIs are defined for type="search", but a UA that refuses
   * must not take the rest of this script down with it.
   */
  function caretToEnd(field) {
    var end = field.value.length;
    try {
      field.setSelectionRange(end, end);
    } catch (err) {
      /* nothing to do: the caret stays where the browser put it */
    }
  }

  var caretPlaced = false;

  /**
   * Correct the caret that `autofocus` leaves at offset 0.
   *
   * Submitting a search navigates to /?q=... and the field is re-rendered
   * with `value` from the markup. Chromium honours `autofocus` without
   * moving the text entry cursor, so the field focuses with the caret
   * before the first character and typing prepends to the old query. This
   * only runs while the field is still the browser's own autofocus
   * target, so a caret the user placed themselves is never moved.
   */
  function placeSearchCaret() {
    if (caretPlaced) {
      return;
    }
    var field = document.querySelector(".search-main");
    if (!field || !field.value || document.activeElement !== field) {
      return;
    }
    caretToEnd(field);
    caretPlaced = true;
  }

  /* A deferred script can run either side of the autofocus flush
     depending on the browser, so try now and again on the next frame. */
  placeSearchCaret();
  window.requestAnimationFrame(placeSearchCaret);

  /* ---------- "/" focuses search ---------- */

  function isTyping(element) {
    if (!element) {
      return false;
    }
    var tag = element.tagName;
    return (
      tag === "INPUT" ||
      tag === "TEXTAREA" ||
      tag === "SELECT" ||
      element.isContentEditable
    );
  }

  document.addEventListener("keydown", function (event) {
    if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey) {
      return;
    }
    if (isTyping(document.activeElement)) {
      return;
    }
    var field =
      document.querySelector(".search-main") ||
      document.getElementById("quick-q");
    if (field) {
      event.preventDefault();
      field.focus();
      field.select();
    }
  });
})();
