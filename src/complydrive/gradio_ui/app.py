from __future__ import annotations

import gradio as gr

from complydrive.agents.assistant import answer_question
from complydrive.config import DISCLAIMER
from complydrive.ml.risk import RiskScorer
from complydrive.services.compliance_score import compute_compliance_score
from complydrive.services.renewals import default_new_expiry, record_renewal
from complydrive.services.reports import build_weekly_digest
from complydrive.store.compliance_store import ComplianceStore


def build_gradio_app(store: ComplianceStore, scorer: RiskScorer) -> gr.Blocks:
    dash = store.dashboard()
    overdue = store.overdue_documents()
    drivers = store.list_drivers()
    driver_choices = [d.driver_id for d in drivers]
    vehicle_ids = ["veh001", "veh002", "veh003"]

    def refresh_dashboard():
        d = store.dashboard()
        o = store.overdue_documents()
        score = compute_compliance_score(store)
        rows = [
            [x.entity_id, x.doc_type, x.expiry_date, x.status, x.days_until_expiry]
            for x in o
        ]
        summary = (
            f"School: {d.school_id} | Score: {score['score']} ({score['band']}) | "
            f"Overdue: {d.overdue_count} | Due soon: {d.due_soon_count} | OK: {d.ok_count}"
        )
        return summary, rows, score["recommendation"]

    def driver_view(driver_id: str):
        driver = store.get_driver(driver_id)
        if not driver:
            return "Driver not found", "", ""
        proc = store.procedure_card("LICENCE")
        steps = "\n".join(f"• {s}" for s in (proc.steps if proc else []))
        from complydrive.ml.policy import score_driver_production

        _score, band, detail = score_driver_production(store, driver_id)
        risk = f"Outreach ({detail['policy']}): {band}. {detail['reason']}"
        docs = "\n".join(f"{d.doc_type}: {d.status} (expires {d.expiry_date})" for d in driver.documents)
        return f"{driver.full_name} | {driver.phone}", docs, f"{steps}\n\n{risk}\n\n{DISCLAIMER}"

    def fees_view():
        lines = [
            f"{f.label}: GH₵{f.amount_ghs_min}-{f.amount_ghs_max} — {f.note}"
            for f in store.sample_fees()
        ]
        return "SAMPLE — not an official fee schedule.\n" + "\n".join(lines) + f"\n\n{DISCLAIMER}"

    def ask(question: str):
        ans = answer_question(question, store)
        cites = "\n".join(f"- {s}" for s in ans.sources) or "- (none)"
        return f"{ans.answer}\n\nSources:\n{cites}\n\n{ans.disclaimer}"

    def digest_view():
        digest = build_weekly_digest(store)
        lines = [
            f"Score: {digest['compliance_score']['score']} ({digest['compliance_score']['band']})",
            f"Overdue: {len(digest['overdue'])} | Due soon: {len(digest['due_soon'])}",
            f"Reminders queued/sent: {digest['reminders']['queued']}/{digest['reminders']['sent']}",
            "Actions:",
            *[f"• {a}" for a in digest["action_items"]],
        ]
        return "\n".join(lines)

    def do_renew(entity_type: str, entity_id: str, doc_type: str):
        try:
            renewed_on = store.today
            new_expiry = default_new_expiry(renewed_on)
            result = record_renewal(
                store.session,
                school_id=store.school_id,
                entity_type=entity_type,
                entity_id=entity_id,
                doc_type=doc_type,
                new_expiry=new_expiry,
                renewed_on=renewed_on,
                actor="gradio",
            )
            store.session.commit()
            return (
                f"Recorded {result['renewal_id']}: {result['doc_type']} "
                f"{result['old_expiry']} → {result['new_expiry']} (late={result['was_late']})"
            )
        except Exception as exc:
            store.session.rollback()
            return f"Error: {exc}"

    with gr.Blocks(title="ComplyDrive GH") as demo:
        gr.Markdown("# ComplyDrive GH — School compliance dashboard")
        gr.Markdown(DISCLAIMER)

        with gr.Tab("School dashboard"):
            summary = gr.Textbox(
                label="Summary",
                value=f"School: {dash.school_id} | Score: {dash.compliance_score} ({dash.compliance_band})",
                interactive=False,
            )
            tip = gr.Textbox(label="Recommendation", interactive=False)
            overdue_table = gr.Dataframe(
                headers=["Entity", "Doc type", "Expiry", "Status", "Days left"],
                value=[
                    [x.entity_id, x.doc_type, x.expiry_date, x.status, x.days_until_expiry] for x in overdue
                ],
                label="Overdue documents",
            )
            refresh = gr.Button("Refresh")
            refresh.click(refresh_dashboard, outputs=[summary, overdue_table, tip])
            demo.load(refresh_dashboard, outputs=[summary, overdue_table, tip])

        with gr.Tab("Driver portal"):
            driver_pick = gr.Dropdown(
                choices=driver_choices,
                label="Select driver",
                value=driver_choices[0] if driver_choices else None,
            )
            name_out = gr.Textbox(label="Driver", interactive=False)
            docs_out = gr.Textbox(label="Documents", lines=4, interactive=False)
            guide_out = gr.Textbox(label="Renewal guide & risk", lines=8, interactive=False)
            driver_pick.change(driver_view, inputs=driver_pick, outputs=[name_out, docs_out, guide_out])
            demo.load(driver_view, inputs=driver_pick, outputs=[name_out, docs_out, guide_out])

        with gr.Tab("Record renewal"):
            et = gr.Dropdown(choices=["driver", "vehicle"], value="driver", label="Entity type")
            eid = gr.Dropdown(choices=driver_choices + vehicle_ids, value=driver_choices[0] if driver_choices else None, label="Entity id")
            dtype = gr.Dropdown(choices=["LICENCE", "ROADWORTHY", "INSURANCE"], value="LICENCE", label="Document")
            renew_out = gr.Textbox(label="Result", interactive=False)
            gr.Button("Record renewal (+1 year)").click(do_renew, inputs=[et, eid, dtype], outputs=renew_out)

        with gr.Tab("Weekly digest"):
            digest_box = gr.Textbox(label="Digest", lines=12, interactive=False)
            demo.load(digest_view, outputs=digest_box)
            gr.Button("Refresh digest").click(digest_view, outputs=digest_box)

        with gr.Tab("Sample fees"):
            fee_box = gr.Textbox(label="Indicative fees", lines=6, interactive=False)
            demo.load(fees_view, outputs=fee_box)

        with gr.Tab("Assistant"):
            q = gr.Textbox(label="Ask a compliance question", placeholder="What is overdue? / DVLA licence steps")
            a = gr.Textbox(label="Answer", lines=10, interactive=False)
            gr.Button("Ask").click(ask, inputs=q, outputs=a)

    return demo
