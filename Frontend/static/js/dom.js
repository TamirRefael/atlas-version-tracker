export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

export class ClientTable {
  constructor(tableSelector, renderRow, pageSize = 8, afterDraw = null) {
    this.table = $(tableSelector);
    this.body = $("tbody", this.table);
    this.pagination = $(`.pagination[data-table="${this.table.id}"]`);
    this.renderRow = renderRow;
    this.afterDraw = afterDraw;
    this.pageSize = pageSize;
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

  getState() {
    return { page: this.page, sortKey: this.sortKey, sortDirection: this.sortDirection };
  }

  restoreState(saved) {
    if (!saved || typeof saved !== "object") return;
    if (typeof saved.sortKey === "string") this.sortKey = saved.sortKey;
    this.sortDirection = saved.sortDirection === -1 ? -1 : 1;
    const page = Number(saved.page);
    if (Number.isInteger(page) && page > 1) this.pendingPage = page;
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
    if (totalPages <= 1) {
      if (this.afterDraw) this.afterDraw();
      return;
    }
    this.addPageButton("‹", Math.max(1, this.page - 1), false, this.page === 1, "העמוד הקודם");
    for (let number = 1; number <= totalPages; number += 1) {
      if (totalPages > 7 && Math.abs(number - this.page) > 2 && number !== 1 && number !== totalPages) continue;
      this.addPageButton(number, number, number === this.page, false, `עמוד ${number}`);
    }
    this.addPageButton("›", Math.min(totalPages, this.page + 1), false, this.page === totalPages, "העמוד הבא");
    if (this.afterDraw) this.afterDraw();
  }

  addPageButton(label, target, active = false, disabled = false, ariaLabel = null) {
    const button = document.createElement("button");
    button.className = `page-button ${active ? "active" : ""}`;
    button.textContent = label;
    button.disabled = disabled;
    if (ariaLabel) button.setAttribute("aria-label", ariaLabel);
    if (active) button.setAttribute("aria-current", "page");
    button.addEventListener("click", () => { this.page = target; this.draw(); this.table.parentElement.scrollTop = 0; });
    this.pagination.append(button);
  }
}
