/** @odoo-module **/

import { Component, onMounted, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

const WELCOME =
    "Halo! Saya S&OP Copilot. Tanyakan margin & piutang yang ditahan, batch hampir expired, " +
    "vendor, atau audit sebuah order.";
const ERROR_TEXT = "Maaf, terjadi gangguan. Coba lagi.";
const TYPING_MS = 600; // purely visual pause before an answer appears
const MAX_MESSAGES = 50;
const MAX_LENGTH = 500;
const STAMP_GAP_MS = 5 * 60 * 1000; // new centred time separator after 5 minutes of silence

function pad(n) {
    return String(n).padStart(2, "0");
}

function delay(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

/**
 * iMessage-style conversation with the rule-based S&OP Copilot (fmcg.sop.copilot).
 * Answers are plain text: each '\n'-separated line is rendered with t-esc.
 */
export class FmcgCopilot extends Component {
    static template = "fmcg_sop_integrity.Copilot";
    static props = {
        openRecords: Function, // (model, ids, label) -> drill-down of the parent cockpit
        onClose: { type: Function, optional: true },
        onEscape: { type: Function, optional: true }, // Esc anywhere inside the panel
    };

    setup() {
        this.orm = useService("orm");
        this.logRef = useRef("log");
        this.inputRef = useRef("input");
        this.maxLength = MAX_LENGTH;
        this.nextId = 1;
        this.alive = true;
        this.state = useState({
            messages: [],
            quickAsks: [],
            text: "",
            waiting: false,
            typing: false,
        });

        onMounted(() => {
            this.push({ side: "in", lines: WELCOME.split("\n"), links: [] });
            this.loadQuickAsks();
        });
        onWillUnmount(() => {
            this.alive = false;
        });

        // Keep the newest message in view.
        useEffect(
            () => {
                const el = this.logRef.el;
                if (el) {
                    el.scrollTop = el.scrollHeight;
                }
            },
            () => [this.state.messages.length, this.state.typing]
        );
    }

    async loadQuickAsks() {
        try {
            const asks = await this.orm.call("fmcg.sop.copilot", "quick_asks", []);
            if (this.alive) {
                this.state.quickAsks = (asks || []).map(String);
            }
        } catch {
            // Quick asks are a convenience; the input still works without them.
        }
    }

    // ---- conversation ------------------------------------------------------------------

    push({ side, lines, links, error = false }) {
        const messages = this.state.messages;
        messages.push({ id: this.nextId++, side, lines, links, error, at: Date.now() });
        if (messages.length > MAX_MESSAGES) {
            messages.splice(0, messages.length - MAX_MESSAGES);
        }
    }

    get canSend() {
        return !this.state.waiting && this.state.text.trim().length > 0;
    }

    async send(raw) {
        const text = String(raw ?? this.state.text).trim().slice(0, MAX_LENGTH);
        if (!text || this.state.waiting) {
            return;
        }
        this.state.text = "";
        if (this.inputRef.el) {
            this.inputRef.el.value = ""; // t-model may not re-render if the text changed this tick
        }
        this.push({ side: "out", lines: [text], links: [] });
        this.state.waiting = true;
        this.state.typing = true;
        let reply;
        try {
            const [result] = await Promise.all([
                this.orm.call("fmcg.sop.copilot", "ask", [text]),
                delay(TYPING_MS),
            ]);
            const answer = String((result && result.answer) || "").trim();
            reply = {
                side: "in",
                // Keep "Rp 1.234" on one line inside the narrow bubble.
                lines: answer ? answer.split("\n").map((l) => l.replace(/Rp /g, "Rp\u00A0")) : [ERROR_TEXT],
                links: ((result && result.links) || []).filter((l) => l.ids && l.ids.length),
                error: !answer,
            };
        } catch {
            reply = { side: "in", lines: [ERROR_TEXT], links: [], error: true };
        }
        if (!this.alive) {
            return;
        }
        this.state.typing = false;
        this.state.waiting = false;
        this.push(reply);
        // Hand focus back to the field only when the panel is actually on screen.
        const input = this.inputRef.el;
        if (input && input.offsetParent !== null) {
            input.focus();
        }
    }

    onKeydown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
            ev.preventDefault();
            this.send();
        }
    }

    onPanelKeydown(ev) {
        if (ev.key === "Escape" && this.props.onEscape) {
            this.props.onEscape(ev);
        }
    }

    openLink(link) {
        return this.props.openRecords(link.model, link.ids, link.label);
    }

    // ---- view model --------------------------------------------------------------------

    stampLabel(ts) {
        const d = new Date(ts);
        const now = new Date();
        const time = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
        if (d.toDateString() === now.toDateString()) {
            return `${_t("Today")} ${time}`;
        }
        return `${d.toLocaleDateString("en-US", { day: "numeric", month: "short" })} ${time}`;
    }

    /**
     * Flat render list: time separators, bubbles (with group/tail flags) and the
     * typing indicator. A bubble carries the tail when it closes its group.
     */
    get rows() {
        const msgs = this.state.messages;
        const rows = [];
        let lastOut = -1;
        msgs.forEach((m, i) => {
            if (m.side === "out") {
                lastOut = i;
            }
        });
        msgs.forEach((m, i) => {
            const prev = msgs[i - 1];
            const stamp = !prev || m.at - prev.at > STAMP_GAP_MS;
            if (stamp) {
                rows.push({ key: `t${m.id}`, type: "stamp", label: this.stampLabel(m.at) });
            }
            const next = msgs[i + 1];
            const nextSide = next
                ? next.at - m.at > STAMP_GAP_MS
                    ? null
                    : next.side
                : this.state.typing
                ? "in"
                : null;
            const first = stamp || !prev || prev.side !== m.side;
            rows.push({
                key: `m${m.id}`,
                type: "msg",
                msg: m,
                first,
                tail: nextSide !== m.side,
                delivered: i === lastOut,
                headline: m.side === "in" && m.lines.length > 1,
            });
        });
        if (this.state.typing) {
            const last = msgs[msgs.length - 1];
            rows.push({ key: "typing", type: "typing", first: !last || last.side !== "in" });
        }
        return rows;
    }
}
