export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

// Row-count choices offered by every table's "rows per page" selector.
export const PAGE_SIZE_OPTIONS = [10, 20, 25, 50, 100];

export class ClientTable {
  constructor(tableSelector, renderRow, pageSize = 20, afterDraw = null) {
    this.table = $(tableSelector);
    this.body = $("tbody", this.table);
    this.pagination = $(`.pagination[data-table="${this.table.id}"]`);
    this.renderRow = renderRow;
    this.afterDraw = afterDraw;
    this.pageSize = pageSize;
    this.pageSizeOptions = this.buildPageSizeOptions(pageSize);
    this.page = 1;
    this.rows = [];
    this.sortKey = "";
    this.sortDirection = 1;
    this.pendingPage = null;
    this.onStateChange = null;
    $$("th[data-sort]", this.table).forEach((header) => {
      // Sortable headers must be reachable and operable by keyboard.
      header.tabIndex = 0;
      header.setAttribute("aria-sort", "none");
      header.addEventListener("click", () => this.sort(header.dataset.sort));
      header.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          this.sort(header.dataset.sort);
        }
      });
    });
  }

  setRows(rows, { resetPage = true } = {}) {
    this.rows = [...rows];
    this.applySort();
    if (this.pendingPage !== null) {
      // A restored page wins over the reset exactly once, on the first data load.
      this.page = this.pendingPage;
      this.pendingPage = null;
    } else if (resetPage) {
      this.page = 1;
    }
    this.draw();
  }

  buildPageSizeOptions(pageSize) {
    // Always offer the standard choices plus whatever size the table starts
    // with (so a restored non-standard size is still selectable), sorted.
    return [...new Set([...PAGE_SIZE_OPTIONS, pageSize])]
      .filter((value) => Number.isInteger(value) && value > 0)
      .sort((a, b) => a - b);
  }

  getState() {
    return {
      page: this.page,
      sortKey: this.sortKey,
      sortDirection: this.sortDirection,
      pageSize: this.pageSize,
    };
  }

  restoreState(saved) {
    if (!saved || typeof saved !== "object") return;
    if (typeof saved.sortKey === "string") this.sortKey = saved.sortKey;
    this.sortDirection = saved.sortDirection === -1 ? -1 : 1;
    const pageSize = Number(saved.pageSize);
    if (Number.isInteger(pageSize) && pageSize > 0) {
      this.pageSize = pageSize;
      this.pageSizeOptions = this.buildPageSizeOptions(pageSize);
    }
    const page = Number(saved.page);
    if (Number.isInteger(page) && page > 1) this.pendingPage = page;
  }

  setPageSize(pageSize) {
    if (!Number.isInteger(pageSize) || pageSize < 1) return;
    this.pageSize = pageSize;
    this.pageSizeOptions = this.buildPageSizeOptions(pageSize);
    this.page = 1;
    this.draw();
  }

  sort(key) {
    this.sortDirection = this.sortKey === key ? -this.sortDirection : 1;
    this.sortKey = key;
    this.applySort();
    this.updateSortIndicators();
    this.draw();
  }

  updateSortIndicators() {
    $$("th[data-sort]", this.table).forEach((header) => {
      header.setAttribute(
        "aria-sort",
        header.dataset.sort !== this.sortKey
          ? "none"
          : this.sortDirection === 1 ? "ascending" : "descending"
      );
    });
  }

  applySort() {
    if (!this.sortKey) return;
    const key = this.sortKey;
    this.rows.sort((a, b) => String(a[key] ?? "").localeCompare(String(b[key] ?? ""), "he", {
      numeric: true, sensitivity: "base"
    }) * this.sortDirection);
  }

  draw() {
    const totalPages = Math.max(1, Math.ceil(this.rows.length / this.pageSize));
    this.page = Math.min(this.page, totalPages);
    if (this.onStateChange) this.onStateChange();
    const start = (this.page - 1) * this.pageSize;
    const visible = this.rows.slice(start, start + this.pageSize);
    // Row renderers contain fixed markup and escape every backend-provided string.
    this.body.innerHTML = visible.length
      ? visible.map(this.renderRow).join("")
      : `<tr><td class="empty-state" colspan="${$("thead tr", this.table).children.length}">לא נמצאו נתונים להצגה</td></tr>`;
    this.pagination.replaceChildren();
    this.pageButtonHost = null;
    if (totalPages > 1) {
      const pages = document.createElement("div");
      pages.className = "page-buttons";
      this.pageButtonHost = pages;
      this.pagination.append(pages);
      this.addPageButton("‹", Math.max(1, this.page - 1), false, this.page === 1, "העמוד הקודם");
      for (let number = 1; number <= totalPages; number += 1) {
        if (totalPages > 7 && Math.abs(number - this.page) > 2 && number !== 1 && number !== totalPages) continue;
        this.addPageButton(number, number, number === this.page, false, `עמוד ${number}`);
      }
      this.addPageButton("›", Math.min(totalPages, this.page + 1), false, this.page === totalPages, "העמוד הבא");
    }
    this.renderPageSizeControl();
    if (this.afterDraw) this.afterDraw();
  }

  renderPageSizeControl() {
    const control = document.createElement("label");
    control.className = "page-size-control";
    const caption = document.createElement("span");
    caption.textContent = "שורות בעמוד";
    const select = document.createElement("select");
    select.setAttribute("aria-label", "מספר שורות בעמוד");
    this.pageSizeOptions.forEach((value) => {
      const option = document.createElement("option");
      option.value = String(value);
      option.textContent = String(value);
      if (value === this.pageSize) option.selected = true;
      select.append(option);
    });
    select.addEventListener("change", () => {
      const next = Number(select.value);
      this.setPageSize(next);
      if (this.onStateChange) this.onStateChange();
    });
    control.append(caption, select);
    this.pagination.append(control);
  }

  addPageButton(label, target, active = false, disabled = false, ariaLabel = null) {
    const button = document.createElement("button");
    button.className = `page-button ${active ? "active" : ""}`;
    button.textContent = label;
    button.disabled = disabled;
    if (ariaLabel) button.setAttribute("aria-label", ariaLabel);
    if (active) button.setAttribute("aria-current", "page");
    button.addEventListener("click", () => { this.page = target; this.draw(); this.table.parentElement.scrollTop = 0; });
    (this.pageButtonHost || this.pagination).append(button);
  }
}
