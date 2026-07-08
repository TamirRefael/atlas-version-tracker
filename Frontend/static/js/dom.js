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
    $$("th[data-sort]", this.table).forEach((header) => {
      header.addEventListener("click", () => this.sort(header.dataset.sort));
    });
  }

  setRows(rows, { resetPage = true } = {}) {
    this.rows = [...rows];
    this.applySort();
    if (resetPage) this.page = 1;
    this.draw();
  }

  sort(key) {
    this.sortDirection = this.sortKey === key ? -this.sortDirection : 1;
    this.sortKey = key;
    this.applySort();
    this.draw();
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
    this.addPageButton("‹", Math.max(1, this.page - 1), false, this.page === 1);
    for (let number = 1; number <= totalPages; number += 1) {
      if (totalPages > 7 && Math.abs(number - this.page) > 2 && number !== 1 && number !== totalPages) continue;
      this.addPageButton(number, number, number === this.page);
    }
    this.addPageButton("›", Math.min(totalPages, this.page + 1), false, this.page === totalPages);
    if (this.afterDraw) this.afterDraw();
  }

  addPageButton(label, target, active = false, disabled = false) {
    const button = document.createElement("button");
    button.className = `page-button ${active ? "active" : ""}`;
    button.textContent = label;
    button.disabled = disabled;
    button.addEventListener("click", () => { this.page = target; this.draw(); });
    this.pagination.append(button);
  }
}
