/** @odoo-module **/

import {
    Component,
    onWillStart,
    onMounted,
    onWillUnmount,
    useEffect,
    useRef,
    useState,
} from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadBundle } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { FmcgCopilot } from "./copilot";

// Chart colours per rule, matching the card each rule feeds (margin/zero-cost -> Royal card,
// forecast -> Canary, overdue/credit -> Obsidian card, shelf life -> Teal).
const PALETTE = {
    royal: "#2563EB",
    royalTint: "#93B4F8",
    teal: "#4B8396",
    obsidian: "#141414",
    obsidianGrey: "#4B5563",
    canary: "#FDE047",
    canaryEdge: "#CA8A04",
};

const RULE_LABELS = {
    margin: _t("Margin"),
    zero_cost: _t("Zero cost"),
    forecast: _t("Forecast cap"),
    overdue: _t("Overdue"),
    credit: _t("Credit limit"),
    shelf_life: _t("Shelf life"),
};
const RULE_COLORS = {
    margin: PALETTE.royal,
    zero_cost: PALETTE.royalTint,
    forecast: PALETTE.canary,
    overdue: PALETTE.obsidian,
    credit: PALETTE.obsidianGrey,
    shelf_life: PALETTE.teal,
};
// Canary needs an edge to read against the light panel.
const RULE_BORDERS = { forecast: PALETTE.canaryEdge };

// Rail views: which cards each view shows, and the native list a second click opens.
const VIEWS = [
    { key: "overview", label: _t("Overview"), cards: null, rules: null },
    { key: "margin", label: _t("Margin & Forecast"), cards: ["margin", "forecast"],
      rules: ["margin", "zero_cost", "forecast"] },
    { key: "shelf", label: _t("Shelf-Life"), cards: ["shelf_life"], rules: ["shelf_life"] },
    { key: "credit", label: _t("Credit & Working Capital"), cards: ["credit"],
      rules: ["overdue", "credit"] },
    { key: "vendors", label: _t("Vendors & Safety Stock"), cards: ["safety"],
      xmlid: "fmcg_sop_integrity.action_fmcg_lead_time" },
];

const CARD_EMPTY = {
    margin: _t("No margin blocks"),
    shelf_life: _t("No shelf-life holds"),
    credit: _t("No credit holds"),
    forecast: _t("No forecast spikes blocked"),
    safety: _t("No safety-stock alerts right now"),
    approvals: _t("No approvals waiting"),
};
const PERIOD_BOUND_CARDS = ["margin", "shelf_life", "credit", "forecast"];

const FUNNEL_LABELS = {
    quotations: _t("Quotations"),
    margin_cleared: _t("Margin & forecast cleared"),
    credit_cleared: _t("Credit & SLA cleared"),
    delivered: _t("Delivered"),
};

// At this viewport width the Copilot is a docked column (open by default); below it, a drawer.
const COPILOT_WIDE_QUERY = "(min-width: 1440px)";

const WEEKDAYS = [_t("Mon"), _t("Tue"), _t("Wed"), _t("Thu"), _t("Fri"), _t("Sat"), _t("Sun")];

const fullNumber = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 });
const compactNumber = new Intl.NumberFormat("id-ID", {
    notation: "compact",
    maximumFractionDigits: 1,
});

function pad(n) {
    return String(n).padStart(2, "0");
}

export class FmcgCockpit extends Component {
    static template = "fmcg_sop_integrity.Cockpit";
    static props = ["*"];
    static components = { FmcgCopilot };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.rootRef = useRef("root");
        this.chartRef = useRef("trendChart");
        this.chart = null;
        this.loadSeq = 0; // guards against out-of-order responses on fast period toggles
        this.views = VIEWS;
        this.weekdays = WEEKDAYS;
        this.state = useState({
            data: null,
            error: false,
            loading: false,
            exporting: false,
            period: "month",
            calendarMonth: null, // 'YYYY-MM' target of the calendar; null = current month
            view: "overview",
            funnelMode: "value",
            copilotWide: false,
            copilotOpen: false,
        });

        // Copilot layout follows the viewport: docked + open when wide, closed drawer otherwise.
        this.wideQuery = window.matchMedia(COPILOT_WIDE_QUERY);
        this.state.copilotWide = this.wideQuery.matches;
        this.state.copilotOpen = this.wideQuery.matches;
        this.onWideChange = (ev) => {
            this.state.copilotWide = ev.matches;
            this.state.copilotOpen = ev.matches;
        };
        this.onResize = () => this.measureTop();
        this.openForCopilot = (model, ids, label) => this.openRecords(label, model, ids);
        this.toggleRef = useRef("chatToggle");
        this.pendingFocus = null; // "input" | "toggle", applied after the next patch
        this.closeCopilot = () => this.setCopilotOpen(false, true);
        // Esc closes only the slide-over drawer; the docked column keeps ✕/toggle for that.
        this.escapeCopilot = (ev) => {
            if (!this.state.copilotWide && this.state.copilotOpen) {
                ev.preventDefault();
                ev.stopPropagation();
                this.setCopilotOpen(false, true);
            }
        };

        onWillStart(() => loadBundle("web.chartjs_lib"));
        onMounted(() => {
            this.wideQuery.addEventListener("change", this.onWideChange);
            window.addEventListener("resize", this.onResize);
            this.measureTop();
            this.load();
        });
        onWillUnmount(() => {
            this.wideQuery.removeEventListener("change", this.onWideChange);
            window.removeEventListener("resize", this.onResize);
        });

        // (Re)draw the chart whenever data or the visible view changes; destroy on change/unmount.
        useEffect(
            () => {
                this.renderChart();
                return () => this.destroyChart();
            },
            () => [this.state.data, this.state.view]
        );
        // The header height can change once data arrives; keep the docked Copilot sized.
        useEffect(
            () => this.measureTop(),
            () => [this.state.data, this.state.copilotWide]
        );
        // Focus hand-off once the slot is visible / hidden (inert is updated by the patch).
        useEffect(
            () => this.applyPendingFocus(),
            () => [this.state.copilotOpen]
        );
    }

    // ---- data ------------------------------------------------------------------------

    async load() {
        const seq = ++this.loadSeq;
        this.state.loading = true;
        try {
            const data = await this.orm.call("fmcg.sop.exception", "cockpit_data", [
                this.state.period,
                this.state.calendarMonth,
            ]);
            if (seq === this.loadSeq) {
                this.state.data = data;
                this.state.error = false;
            }
        } catch (e) {
            if (seq === this.loadSeq) {
                this.state.error = true;
            }
            throw e;
        } finally {
            if (seq === this.loadSeq) {
                this.state.loading = false;
            }
        }
    }

    setPeriod(period) {
        if (period !== this.state.period && !this.state.loading) {
            this.state.period = period;
            this.load();
        }
    }

    /** Executive PDF / register CSV for the current period; the server returns the action. */
    async exportReport(kind) {
        if (this.state.loading || this.state.exporting) {
            return;
        }
        this.state.exporting = true;
        try {
            const method = kind === "pdf" ? "action_cockpit_pdf" : "action_cockpit_csv";
            const result = await this.orm.call("fmcg.sop.exception", method, [this.state.period]);
            await this.action.doAction(result);
        } finally {
            this.state.exporting = false;
        }
    }

    /** Move the calendar by whole months; the whole payload is refetched (latest click wins). */
    shiftCalendar(delta) {
        const current = this.state.calendarMonth || this.state.data.calendar.month;
        const [year, month] = current.split("-").map(Number);
        const d = new Date(year, month - 1 + delta, 1);
        this.state.calendarMonth = `${d.getFullYear()}-${pad(d.getMonth() + 1)}`;
        this.load();
    }

    setFunnelMode(mode) {
        this.state.funnelMode = mode;
    }

    // ---- formatting ------------------------------------------------------------------

    rp(value) {
        const n = Math.round(value || 0);
        return `${n < 0 ? "-" : ""}Rp ${fullNumber.format(Math.abs(n))}`;
    }

    /** Large KPI form: compact id-ID notation from one billion up ("Rp 1,2 M"). */
    rpCompact(value) {
        const n = Math.round(value || 0);
        if (Math.abs(n) < 1e9) {
            return this.rp(n);
        }
        return `${n < 0 ? "-" : ""}Rp ${compactNumber.format(Math.abs(n))}`;
    }

    num(value) {
        return fullNumber.format(value || 0);
    }

    deltaPill(kpi, goodWhenUp) {
        const d = kpi.delta_pct;
        if (d === null || d === undefined) {
            return { text: _t("new"), cls: "is-neutral" };
        }
        // a near-empty previous period makes the ratio meaningless; cap what is shown
        const shown = Math.abs(d) > 999 ? `${d > 0 ? ">+" : "<-"}999%` : null;
        const text = shown || `${d > 0 ? "+" : ""}${String(d).replace(".", ",")}%`;
        if (!goodWhenUp || d === 0) {
            return { text, cls: "is-neutral" };
        }
        return { text, cls: d > 0 ? "is-up" : "is-down" };
    }

    get periodPhrase() {
        return this.state.period === "30d" ? _t("in the last 30 days") : _t("this month");
    }

    // ---- view model ------------------------------------------------------------------

    get currentView() {
        return VIEWS.find((v) => v.key === this.state.view);
    }

    get isOverview() {
        return this.state.view === "overview";
    }

    get visibleCards() {
        const cards = this.state.data ? this.state.data.cards : [];
        const keys = this.currentView.cards;
        return keys ? cards.filter((c) => keys.includes(c.key)) : cards;
    }

    /** Grid cells in the card area: cards plus the side panel of the credit/shelf views. */
    get gridItems() {
        const extra = ["credit", "shelf"].includes(this.state.view) ? 1 : 0;
        return this.visibleCards.length + extra;
    }

    cardEmpty(card) {
        if (card.ids.length) {
            return false;
        }
        const base = CARD_EMPTY[card.key] || _t("Nothing to show");
        return PERIOD_BOUND_CARDS.includes(card.key) ? `${base} ${this.periodPhrase}` : base;
    }

    get kpis() {
        const k = this.state.data.kpis;
        return [
            {
                key: "protected",
                icon: "shield",
                value: this.rpCompact(k.protected.value),
                title: this.rp(k.protected.value),
                pill: this.deltaPill(k.protected, true),
                label: _t("Rupiah protected"),
            },
            {
                key: "blocked",
                icon: "block",
                value: this.num(k.blocked.value),
                title: "",
                pill: this.deltaPill(k.blocked, false),
                label: _t("Exceptions blocked"),
            },
            {
                key: "awaiting",
                icon: "clock",
                value: this.num(k.awaiting.value),
                title: "",
                pill: null,
                label: _t("Awaiting approval"),
            },
            {
                key: "wc",
                icon: "wallet",
                value: this.rpCompact(k.wc_at_risk.value),
                title: this.rp(k.wc_at_risk.value),
                pill: null,
                label: _t("Working capital at risk"),
            },
        ];
    }

    get funnel() {
        const stages = this.state.data.funnel;
        const byValue = this.state.funnelMode === "value";
        return stages.map((s, i) => ({
            ...s,
            label: FUNNEL_LABELS[s.stage] || s.stage,
            display: byValue ? this.rp(s.value) : this.num(s.count),
            width: 100 - i * 12,
            offset: i * 6,
        }));
    }

    get funnelHeadline() {
        const first = this.state.data.funnel[0];
        return this.state.funnelMode === "value" ? this.rp(first.value) : this.num(first.count);
    }

    get calendar() {
        const [year, month] = this.state.data.calendar.month.split("-").map(Number);
        const days = this.state.data.calendar.days;
        const first = new Date(year, month - 1, 1);
        const count = new Date(year, month, 0).getDate();
        const lead = (first.getDay() + 6) % 7; // Monday-first
        const now = new Date();
        const todayKey = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
        const cells = [];
        for (let i = 0; i < lead; i++) {
            cells.push({ key: `lead-${i}`, blank: true });
        }
        for (let d = 1; d <= count; d++) {
            const key = `${year}-${pad(month)}-${pad(d)}`;
            const info = days[key] || { expiries: [], receipts: [] };
            cells.push({
                key,
                blank: false,
                day: d,
                today: key === todayKey,
                expiries: info.expiries,
                receipts: info.receipts,
                active: info.expiries.length + info.receipts.length > 0,
            });
        }
        while (cells.length % 7) {
            cells.push({ key: `trail-${cells.length}`, blank: true });
        }
        return {
            title: first.toLocaleDateString("en-US", { month: "long", year: "numeric" }),
            cells,
            empty: !Object.keys(days).length,
        };
    }

    dayTitle(cell) {
        const parts = [];
        if (cell.expiries.length) {
            parts.push(`${cell.expiries.length} ${_t("lot(s) expiring")}`);
        }
        if (cell.receipts.length) {
            parts.push(`${cell.receipts.length} ${_t("receipt(s) due")}`);
        }
        return parts.join(" · ");
    }

    get trendEmpty() {
        return !this.state.data.trend.some((m) =>
            Object.values(m.counts).some((n) => n > 0)
        );
    }

    get wcParts() {
        const wc = this.state.data.money.wc_at_risk;
        return [
            { key: "overdue", label: _t("Overdue receivables"), part: wc.overdue },
            { key: "near_expiry", label: _t("Near-expiry stock (30 days)"), part: wc.near_expiry },
        ];
    }

    // ---- copilot panel ----------------------------------------------------------------

    /**
     * Drawer: fixed-positioned, starting where the cockpit starts (below the navbar).
     * Docked column: as tall as the viewport left below the header, so the composer is
     * on screen without scrolling.
     */
    measureTop() {
        const el = this.rootRef.el;
        if (!el) {
            return;
        }
        const rootTop = el.getBoundingClientRect().top;
        el.style.setProperty("--fmcg-top", `${Math.max(0, rootTop)}px`);
        const body = el.querySelector(".o_fmcg_body");
        if (body) {
            const bodyTop = body.getBoundingClientRect().top - rootTop + el.scrollTop;
            el.style.setProperty("--fmcg-cp-h", `${Math.max(480, el.clientHeight - bodyTop - 24)}px`);
        }
    }

    /**
     * @param {boolean} open
     * @param {boolean} [moveFocus] user-initiated: drawer opening focuses the input,
     *   any close returns focus to the header toggle (never left on <body>).
     */
    setCopilotOpen(open, moveFocus = false) {
        if (moveFocus) {
            this.pendingFocus = open ? (this.state.copilotWide ? null : "input") : "toggle";
        }
        this.state.copilotOpen = open;
        if (open) {
            this.measureTop();
        }
    }

    toggleCopilot() {
        this.setCopilotOpen(!this.state.copilotOpen, true);
    }

    applyPendingFocus() {
        const target = this.pendingFocus;
        this.pendingFocus = null;
        const root = this.rootRef.el;
        if (!target || !root) {
            return;
        }
        if (target === "toggle") {
            this.toggleRef.el?.focus();
            return;
        }
        const input = root.querySelector(".o_fmcg_cp_input");
        const el = input && !input.disabled ? input : root.querySelector(".o_fmcg_cp_close");
        el?.focus({ preventScroll: true });
    }

    // ---- navigation ------------------------------------------------------------------

    openRecords(name, model, ids) {
        if (!ids || !ids.length) {
            return;
        }
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: String(name),
            res_model: model,
            domain: [["id", "in", ids]],
            views: [
                [false, "list"],
                [false, "form"],
            ],
            target: "current",
        });
    }

    /** Target of every ↗ button: {xmlid} or {name, model, ids}. */
    open(spec) {
        if (spec.xmlid) {
            return this.action.doAction(spec.xmlid);
        }
        return this.openRecords(spec.name, spec.model, spec.ids);
    }

    openApproval(row) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "fmcg.sop.exception",
            res_id: row.id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openDay(cell, kind) {
        if (kind === "receipts" || !cell.expiries.length) {
            return this.openRecords(_t("Incoming receipts"), "stock.picking", cell.receipts);
        }
        return this.openRecords(_t("Expiring lots"), "stock.lot", cell.expiries);
    }

    onRailClick(view) {
        if (this.state.view !== view.key) {
            this.state.view = view.key;
            return;
        }
        if (view.xmlid) {
            return this.action.doAction(view.xmlid);
        }
        if (!view.rules) {
            return this.action.doAction("fmcg_sop_integrity.action_fmcg_sop_exception");
        }
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: String(view.label),
            res_model: "fmcg.sop.exception",
            domain: [["rule", "in", view.rules]],
            views: [
                [false, "list"],
                [false, "form"],
            ],
            target: "current",
        });
    }

    // ---- chart -----------------------------------------------------------------------

    renderChart() {
        const canvas = this.chartRef.el;
        if (!canvas || !this.state.data || !window.Chart) {
            return;
        }
        const trend = this.state.data.trend;
        const labels = trend.map((m) => {
            const [y, mo] = m.month.split("-").map(Number);
            return new Date(y, mo - 1, 1).toLocaleDateString("en-US", { month: "short" });
        });
        const datasets = Object.keys(RULE_LABELS).map((rule) => ({
            label: String(RULE_LABELS[rule]),
            data: trend.map((m) => m.counts[rule] || 0),
            backgroundColor: RULE_COLORS[rule],
            borderColor: RULE_BORDERS[rule] || RULE_COLORS[rule],
            borderWidth: RULE_BORDERS[rule] ? 1 : 0,
            borderRadius: 6,
            borderSkipped: false,
            maxBarThickness: 22,
        }));
        const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        // Ink colours come from the palette variables on the cockpit root.
        const css = getComputedStyle(canvas.closest(".o_fmcg_cockpit") || canvas);
        const token = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
        const ink = token("--fmcg-ink", "#18181B");
        const ink2 = token("--fmcg-ink-2", "#52525B");
        const ink3 = token("--fmcg-ink-3", "#A1A1AA");
        this.chart = new window.Chart(canvas, {
            type: "bar",
            data: { labels, datasets },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: reduceMotion ? false : { duration: 400 },
                plugins: {
                    legend: {
                        position: "bottom",
                        labels: { boxWidth: 8, boxHeight: 8, usePointStyle: true, color: ink2 },
                    },
                    tooltip: { backgroundColor: ink, cornerRadius: 10, padding: 10 },
                },
                scales: {
                    x: { stacked: true, grid: { display: false }, ticks: { color: ink2 } },
                    y: {
                        stacked: true,
                        beginAtZero: true,
                        ticks: { precision: 0, color: ink3 },
                        grid: { color: "rgba(24,24,27,0.06)" },
                        border: { display: false },
                    },
                },
            },
        });
    }

    destroyChart() {
        if (this.chart) {
            this.chart.destroy();
            this.chart = null;
        }
    }
}

registry.category("actions").add("fmcg_sop_integrity.cockpit", FmcgCockpit);
