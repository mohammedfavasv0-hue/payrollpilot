// Table search, filters, paging, totals, clickable rows and the detail drawer.
(function () {
  var PAGE_SIZE = 25;

  function money(cents) {
    return (cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  document.querySelectorAll("[data-table]").forEach(function (card) {
    var rows = Array.from(card.querySelectorAll("tr[data-row]"));
    var search = card.querySelector("[data-search]");
    var filters = Array.from(card.querySelectorAll("[data-filter]"));
    var showing = card.querySelector("[data-showing]");
    var previous = card.querySelector("[data-prev]");
    var next = card.querySelector("[data-next]");
    var page = 0;

    function matches(row) {
      var words = search ? search.value.trim().toLowerCase() : "";
      if (words && row.textContent.replace(/\s+/g, " ").toLowerCase().indexOf(words) === -1) {
        return false;
      }
      return filters.every(function (filter) {
        return !filter.value || row.getAttribute("data-" + filter.dataset.filter) === filter.value;
      });
    }

    function render() {
      var found = rows.filter(matches);
      page = Math.max(0, Math.min(page, Math.ceil(found.length / PAGE_SIZE) - 1));
      var start = page * PAGE_SIZE;
      var visible = found.slice(start, start + PAGE_SIZE);
      rows.forEach(function (row) { row.hidden = visible.indexOf(row) === -1; });
      if (showing) {
        showing.textContent = found.length
          ? "Showing " + (start + 1) + "–" + (start + visible.length) + " of " + found.length
          : "Showing 0 of 0";
        previous.disabled = page === 0;
        next.disabled = start + PAGE_SIZE >= found.length;
      }
      // Totals cover every row that matches, on all pages. Added in fils to stay exact.
      card.querySelectorAll("[data-total]").forEach(function (cell) {
        var sum = found.reduce(function (total, row) {
          var value = row.querySelector('[data-col="' + cell.dataset.total + '"]');
          return total + Math.round(parseFloat(value.dataset.value) * 100);
        }, 0);
        cell.textContent = money(sum);
      });
    }

    if (search) {
      search.addEventListener("input", function () { page = 0; render(); });
      search.addEventListener("keydown", function (event) {
        if (event.key === "Enter") { event.preventDefault(); }
      });
    }
    filters.forEach(function (filter) {
      filter.addEventListener("change", function () { page = 0; render(); });
    });
    if (previous) { previous.addEventListener("click", function () { page -= 1; render(); }); }
    if (next) { next.addEventListener("click", function () { page += 1; render(); }); }
    render();
  });

  var drawer = document.getElementById("drawer");
  var opener = null;

  function closeDrawer() {
    if (drawer && !drawer.hidden) {
      drawer.hidden = true;
      if (opener) { opener.focus(); }
    }
  }

  function openDrawer(id) {
    var body = drawer.querySelector("[data-drawer-body]");
    body.replaceChildren(document.getElementById(id).content.cloneNode(true));
    drawer.hidden = false;
    drawer.querySelector("[data-close]").focus();
  }

  document.addEventListener("click", function (event) {
    if (event.target.closest("[data-close]")) { closeDrawer(); return; }
    var row = event.target.closest("tr[data-drawer], tr[data-href]");
    // Links and form fields inside a row keep their own behaviour.
    var control = event.target.closest("a, input, select, label, button:not([data-open])");
    if (!row || control) { return; }
    if (row.dataset.href) { location.href = row.dataset.href; return; }
    opener = row.querySelector("[data-open]");
    openDrawer(row.dataset.drawer);
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") { closeDrawer(); }
  });

  document.querySelectorAll("[data-autosubmit]").forEach(function (input) {
    input.addEventListener("change", function () { input.form.requestSubmit(); });
  });
})();
