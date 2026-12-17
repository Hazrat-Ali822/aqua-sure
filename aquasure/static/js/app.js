// Navigation drawer for the ERP on phones (the sidebar is always open on wider screens).
(function () {
  "use strict";

  const toggle = document.querySelector(".app-menu-toggle");
  const menu = document.getElementById("app-menu");
  const closeButton = document.querySelector(".app-menu-close");
  const backdrop = document.querySelector(".app-menu-backdrop");
  if (!toggle || !menu || !closeButton || !backdrop) {
    return;
  }

  // Matches the phone breakpoint in app.css.
  const phone = window.matchMedia("(max-width: 860px)");
  // While the drawer is open, the page behind it can't be focused or used.
  const behind = [
    document.querySelector(".skip-link"),
    document.querySelector(".app-sidebar-head"),
    document.querySelector(".app-topbar"),
    document.getElementById("main"),
  ].filter(Boolean);

  function isOpen() {
    return menu.classList.contains("is-open");
  }

  function setOpen(open) {
    menu.classList.toggle("is-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    backdrop.hidden = !open;
    document.documentElement.classList.toggle("app-menu-open", open);
    behind.forEach(function (element) {
      element.inert = open;
    });
  }

  function closeAndReturnFocus() {
    setOpen(false);
    toggle.focus();
  }

  // Without this script the menu stays open below the logo, so nobody is ever locked out of it.
  menu.classList.add("is-drawer");
  toggle.hidden = false;
  setOpen(false);

  toggle.addEventListener("click", function () {
    setOpen(true);
    closeButton.focus();
  });
  closeButton.addEventListener("click", closeAndReturnFocus);
  backdrop.addEventListener("click", closeAndReturnFocus);

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && isOpen()) {
      closeAndReturnFocus();
    }
  });

  // The drawer only exists on phones; close it if the screen widens, or the page would stay inert.
  phone.addEventListener("change", function () {
    if (!phone.matches && isOpen()) {
      setOpen(false);
    }
  });
})();

// The profile menu at the top right (a <details>, so it opens without this script): it closes on a click
// anywhere else, on Escape, and after a button that opens something of its own (the PIN panel).
(function () {
  "use strict";

  const menus = document.querySelectorAll("details.account-menu");
  if (!menus.length) {
    return;
  }

  menus.forEach(function (menu) {
    menu.addEventListener("click", function (event) {
      if (event.target instanceof Element && event.target.closest("[data-closes-menu]")) {
        menu.open = false;
      }
    });
  });

  document.addEventListener("click", function (event) {
    menus.forEach(function (menu) {
      if (menu.open && !menu.contains(event.target)) {
        menu.open = false;
      }
    });
  });

  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") {
      return;
    }
    menus.forEach(function (menu) {
      if (menu.open) {
        menu.open = false;
        menu.querySelector("summary").focus();
      }
    });
  });
})();

// Filters apply on their own: a dropdown as soon as an option is chosen, a search or date box
// shortly after the typing stops. Without this script the button stays, so the filters still work.
(function () {
  "use strict";

  const TYPING_PAUSE_MS = 600;
  const FOCUS_KEY = "filter-focus";

  // After a typed filter reloads the page, put the cursor back so the typing can go on.
  let focusId = null;
  try {
    focusId = window.sessionStorage.getItem(FOCUS_KEY);
    window.sessionStorage.removeItem(FOCUS_KEY);
  } catch (error) {
    focusId = null;
  }
  const refocus = focusId ? document.getElementById(focusId) : null;
  if (refocus) {
    refocus.focus();
    if (refocus.type === "search" || refocus.type === "text") {
      refocus.setSelectionRange(refocus.value.length, refocus.value.length);
    }
  }

  document.querySelectorAll("form[data-auto-submit]").forEach(function (form) {
    const button = form.querySelector('button[type="submit"]');
    if (button) {
      // Still the form's default button, so Enter in a box keeps working.
      button.hidden = true;
    }

    let timer = null;

    form.querySelectorAll("select").forEach(function (select) {
      select.addEventListener("change", function () {
        window.clearTimeout(timer);
        form.requestSubmit();
      });
    });

    form.querySelectorAll('input:not([type="hidden"])').forEach(function (input) {
      const applied = input.value;
      input.addEventListener("input", function () {
        window.clearTimeout(timer);
        timer = window.setTimeout(function () {
          if (input.value === applied) {
            return;
          }
          try {
            window.sessionStorage.setItem(FOCUS_KEY, input.id);
          } catch (error) {
            // The filter still applies; only the cursor is not put back.
          }
          form.requestSubmit();
        }, TYPING_PAUSE_MS);
      });
    });
  });
})();

// Item rows on forms (sale items, recipe materials, product sizes): "Add another" copies a blank row.
(function () {
  "use strict";

  document.querySelectorAll("[data-formset]").forEach(function (section) {
    const prefix = section.getAttribute("data-formset");
    const total = section.querySelector('input[name="' + prefix + '-TOTAL_FORMS"]');
    const max = section.querySelector('input[name="' + prefix + '-MAX_NUM_FORMS"]');
    const rows = section.querySelector("[data-formset-rows]");
    const template = section.querySelector("template[data-formset-template]");
    const button = section.querySelector("[data-add-row]");
    if (!total || !rows || !template || !button) {
      return;
    }
    button.hidden = false;

    button.addEventListener("click", function () {
      const index = Number(total.value);
      if (max && index >= Number(max.value)) {
        return;
      }
      const html = template.innerHTML.split("__prefix__").join(String(index)).split("__num__").join(String(index + 1));
      const holder = document.createElement("div");
      holder.innerHTML = html;
      const row = holder.firstElementChild;
      rows.appendChild(row);
      total.value = String(index + 1);
      const first = row.querySelector("select, input:not([type=hidden])");
      if (first) {
        first.focus();
      }
      section.dispatchEvent(new CustomEvent("rows-changed", { bubbles: true }));
    });
  });
})();

// New sale: each line's price and the sale total at today's prices, as you choose and type.
(function () {
  "use strict";

  const data = document.getElementById("price-table");
  const totalBox = document.querySelector("[data-sale-total]");
  const customer = document.getElementById("id_customer");
  if (!data || !totalBox || !customer) {
    return;
  }
  const table = JSON.parse(data.textContent);
  const totalAmount = totalBox.querySelector("[data-sale-total-amount]");
  const money = new Intl.NumberFormat("en-PK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  function priceOf(variantId) {
    const customerId = customer.value;
    const special = table.special[customerId] || {};
    if (special[variantId] !== undefined) {
      return Number(special[variantId]);
    }
    const general = table.general[table.customers[customerId]] || {};
    return general[variantId] !== undefined ? Number(general[variantId]) : null;
  }

  function update() {
    let total = 0;
    let lines = 0;
    document.querySelectorAll("[data-formset-row]").forEach(function (row) {
      const product = row.querySelector('select[name$="-product_variant"]');
      const qty = row.querySelector('input[name$="-quantity"]');
      const out = row.querySelector("[data-line-price]");
      if (!product || !qty || !out) {
        return;
      }
      const quantity = Number(qty.value);
      if (!customer.value || !product.value || !quantity) {
        out.textContent = "";
        return;
      }
      const price = priceOf(product.value);
      if (price === null) {
        out.textContent = "No price set for this customer";
        return;
      }
      const line = price * quantity;
      total += line;
      lines += 1;
      out.textContent = "PKR " + money.format(price) + " each = PKR " + money.format(line);
    });
    totalBox.hidden = lines === 0;
    totalAmount.textContent = "PKR " + money.format(total);
  }

  // A customer who may buy on credit starts on "On credit", everyone else on "Paid in full".
  const pay = customer.form.elements.pay;
  if (pay && table.credit) {
    customer.addEventListener("change", function () {
      pay.value = table.credit.indexOf(customer.value) === -1 ? "full" : "credit";
      pay.dispatchEvent(new Event("change", { bubbles: true }));
    });
  }

  document.addEventListener("input", update);
  document.addEventListener("change", update);
  document.addEventListener("rows-changed", update);
  update();
})();

// Lists: a click anywhere on a row opens it, like its Open or Edit link.
(function () {
  "use strict";

  document.querySelectorAll("tr[data-href]").forEach(function (row) {
    row.addEventListener("click", function (event) {
      // Let real links and buttons inside the row, and text selection, work as usual.
      if (event.target.closest("a, button, input, select, label") || String(window.getSelection())) {
        return;
      }
      window.location.href = row.getAttribute("data-href");
    });
  });
})();

// Phones: the filters fold behind one "Filters" button, so the list starts near the top.
(function () {
  "use strict";

  const phone = window.matchMedia("(max-width: 860px)");
  document.querySelectorAll("form.list-filters").forEach(function (form) {
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "btn btn-outline btn-sm filter-toggle";
    toggle.textContent = "Filters";
    form.parentNode.insertBefore(toggle, form);

    // Open from the start when a search or filter is already in use.
    const inUse = window.location.search.replace(/[?&]page=\d+/, "").length > 1;

    function setOpen(open) {
      form.classList.toggle("is-folded", !open);
      toggle.setAttribute("aria-expanded", String(open));
    }

    function fit() {
      toggle.hidden = !phone.matches;
      setOpen(!phone.matches || inUse);
    }

    toggle.addEventListener("click", function () {
      setOpen(form.classList.contains("is-folded"));
    });
    phone.addEventListener("change", fit);
    fit();
  });
})();

// "Custom" above a report or list: the From and To boxes stay out of the way until it is chosen.
(function () {
  "use strict";

  document.querySelectorAll("[data-custom-dates]").forEach(function (link) {
    const box = document.getElementById(link.getAttribute("href").slice(1));
    if (!box) {
      return;
    }
    const form = box.form;
    const fields = [box, form.elements.namedItem("end")].map(function (input) {
      return input && input.closest(".field");
    });
    // A form with nothing but the two dates goes away altogether, with its "Filters" button on a phone.
    const datesOnly = !form.querySelector('select, input:not([type="hidden"]):not([name="start"]):not([name="end"])');
    const toggle = form.parentNode.querySelector(".filter-toggle");

    function show(visible) {
      fields.forEach(function (field) {
        if (field) {
          field.hidden = !visible;
        }
      });
      if (datesOnly) {
        form.hidden = !visible;
        if (toggle) {
          toggle.style.display = visible ? "" : "none";
        }
      }
    }

    show(link.hasAttribute("aria-current"));
    link.addEventListener("click", function (event) {
      event.preventDefault();
      show(true);
      form.classList.remove("is-folded");
      if (toggle) {
        toggle.setAttribute("aria-expanded", "true");
      }
      box.focus();
    });
  });
})();

// Printable bill: the Print button opens the browser's print window.
(function () {
  "use strict";

  document.querySelectorAll("[data-print]").forEach(function (button) {
    button.addEventListener("click", function () {
      window.print();
    });
  });
})();

// Sign-in and change password: "Show password" turns the password boxes of the form into plain text.
(function () {
  "use strict";

  document.querySelectorAll("[data-show-password]").forEach(function (box) {
    const form = box.closest("form");
    const toggle = box.querySelector('input[type="checkbox"]');
    const fields = form ? form.querySelectorAll('input[type="password"]') : [];
    if (!toggle || !fields.length) {
      return;
    }
    box.hidden = false;
    toggle.checked = false;
    toggle.addEventListener("change", function () {
      fields.forEach(function (field) {
        field.type = toggle.checked ? "text" : "password";
      });
    });
    // Back to hidden dots before sending, so the browser does not save the password as plain text.
    form.addEventListener("submit", function () {
      fields.forEach(function (field) {
        field.type = "password";
      });
    });
  });
})();

// Top bar tabs: a long row scrolls sideways. Bring the open page's tab into view, fade the edge where more
// tabs are hidden, and let the mouse wheel move the row while the pointer is over it.
(function () {
  "use strict";

  const tabs = document.querySelector(".topbar-tabs ul");
  if (!tabs) {
    return;
  }
  const open = tabs.querySelector("a[aria-current]");
  if (open) {
    // Only the row moves; the page never shifts up or down.
    tabs.scrollLeft = open.offsetLeft - (tabs.clientWidth - open.offsetWidth) / 2;
  }

  function showHiddenTabs() {
    tabs.classList.toggle("has-more-left", tabs.scrollLeft > 1);
    tabs.classList.toggle("has-more-right", tabs.scrollLeft + tabs.clientWidth < tabs.scrollWidth - 1);
  }

  tabs.addEventListener("scroll", showHiddenTabs, { passive: true });
  window.addEventListener("resize", showHiddenTabs);
  tabs.addEventListener(
    "wheel",
    function (event) {
      // Take the wheel only while the row can still move that way, so the page scrolls again at either end.
      const next = Math.min(tabs.scrollWidth - tabs.clientWidth, Math.max(0, tabs.scrollLeft + event.deltaY));
      if (Math.abs(event.deltaY) > Math.abs(event.deltaX) && next !== tabs.scrollLeft) {
        tabs.scrollLeft = next;
        event.preventDefault();
      }
    },
    { passive: false }
  );
  showHiddenTabs();
})();

// A box marked data-show-when="<field name>:<value>" is shown only while that other box of the same form has
// the value, for example Paid from on the expense form shows only for an expense paid now. Without this
// script every box stays visible, and the server ignores a box that does not apply.
(function () {
  "use strict";

  document.querySelectorAll("[data-show-when]").forEach(function (box) {
    const rule = box.getAttribute("data-show-when").split(":");
    const form = box.closest("form");
    const controller = form && form.elements[rule[0]];
    if (!controller) {
      return;
    }
    function update() {
      box.hidden = controller.value !== rule[1];
    }
    controller.addEventListener("change", update);
    update();
  });
})();
