/* Opcode front-end: copy buttons, filter auto-submit, search focus.
   No framework, no build step. */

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
