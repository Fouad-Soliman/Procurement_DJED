"""Streamlit interface for the approval review. All decisions come from engine.py."""
import difflib
import json
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

import engine
import review

STATUS = {
    "decided": ("Decided", "green", ":material/check_circle:"),
    "disputed": ("Disputed", "orange", ":material/help:"),
    "insufficient_information": ("Insufficient information", "gray", ":material/info:"),
}
BASIS = {"submitted": "submission date", "last_amended": "amendment date", "approved": "approval date"}
CATEGORIES = {
    "services": "Services",
    "office_supplies": "Office supplies",
    "it_hardware": "IT hardware",
    "software": "Software",
    "spare_parts": "Spare parts",
}
SITES = ["Cairo Head Office", "Alexandria Depot"]
DEFAULT_REQUEST = "PR-015"


# Wording

def show_date(value):
    d = date.fromisoformat(value)
    return f"{d.day} {d:%b %Y}"


def show_route(route):
    return " → ".join(route)


def doc_text(doc):
    return (engine.DATA / doc["file"]).read_text(encoding="utf-8")


def doc_title(doc):
    title = doc_text(doc).splitlines()[0].removeprefix("# ")
    if doc["kind"] == "policy":
        title += f", Revision {doc['doc_id'].rsplit('r', 1)[1]}"
    return title


def join_words(words, last="or"):
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} {last} {words[-1]}"


def conditions(readings, route):
    """Say in words which open readings lead to a route."""
    bases = list(dict.fromkeys(r["date_basis"] for r in readings))
    memos = {r["memo_authority"] for r in readings}
    dates = {r["date_basis"]: r["date"] for r in readings}
    if len(bases) == 3 and dates["last_amended"] == dates["submitted"]:
        bases.remove("last_amended")  # never amended, so it adds nothing
    groups = {}
    for basis in bases:
        hits = frozenset(r["memo_authority"] for r in readings if r["date_basis"] == basis and r["route"] == route)
        if hits:
            groups.setdefault(hits, []).append(basis)
    lines = []
    for hits, matched in groups.items():
        if len(matched) == len(bases) > 1:
            text = "Whichever date decides the rules"
        else:
            text = f"If the {join_words([f'{BASIS[b]} ({show_date(dates[b])})' for b in matched])} decides the rules"
        if len(memos) > 1 and hits != memos:
            text += f", and the memo is {next(iter(hits))}"
        lines.append(text)
    return lines


# Shared pieces

def settings_sidebar():
    with st.sidebar:
        st.subheader("Team decisions")
        st.selectbox("Which date decides the rules?", ["unsettled", *engine.DATE_BASES], key="date_basis",
                     format_func=lambda v: "Not settled" if v == "unsettled" else BASIS[v].capitalize())
        st.selectbox("Is the memo binding?", ["unsettled", *engine.MEMO_POSITIONS], key="memo_authority",
                     format_func={"unsettled": "Not settled", "binding": "Yes, binding", "advisory": "No, advice only"}.get)
        st.toggle("Apply policy Revision 3", key="with_edit",
                  help="Lowers the clause 2.2 limit from EGP 150,000 to EGP 120,000 from 1 February 2026.")


def highlighted(doc, clause):
    """The full document as markdown, with one clause marked."""
    lines = []
    for line in doc_text(doc).splitlines():
        if clause and line.startswith(f"**{clause}** "):
            line = f"**{clause}** :blue-background[{line.split('** ', 1)[1]}]"
        elif line.startswith("#"):
            line = "####" + line.lstrip("#")
        elif line:
            line += "  "
        lines.append(line)
    return "\n".join(lines)


def show_citations(data, decision):
    docs = {d["doc_id"]: d for d in data["documents"]}
    for item in decision["evidence"]:
        doc_id, clause = item["clause"].split(":")
        doc = docs[doc_id]
        with st.container(border=True):
            st.markdown(f"**{doc_title(doc)}, clause {clause}**")
            st.markdown(f"“{item['quote']}”")
            dates = f"Issued {show_date(doc['issued'])}. In effect from {show_date(doc['effective_from'])}"
            if doc["effective_to"]:
                dates += f" to {show_date(doc['effective_to'])}"
            st.caption(f"{dates}. Reference {item['clause']}.")
            if doc["authority"] == "unsettled":
                st.warning(f"The authority of this document is not settled. {doc['note']}", icon=":material/gavel:")
            with st.expander("Show in the full document"):
                st.markdown(highlighted(doc, clause))


def show_timeline(data, decision):
    readings = decision["readings"]
    dates = {r["date_basis"]: r["date"] for r in readings}
    approved = any(e["type"] == "approved" for e in decision["request"]["events"])
    if len(dates) == 3 and dates["last_amended"] == dates["submitted"]:
        del dates["last_amended"]
    names = {"submitted": "Submitted", "last_amended": "Amended", "approved": "Approved" if approved else "Not yet approved"}
    points = pd.DataFrame([{"row": names[b], "date": pd.Timestamp(d), "label": show_date(d)} for b, d in dates.items()])
    start = points["date"].min() - pd.Timedelta(days=75)
    end = points["date"].max() + pd.Timedelta(days=75)

    replaced = {d["replaces"]: d["effective_from"] for d in data["documents"] if d["replaces"]}
    bars = []
    for doc in data["documents"]:
        begins = pd.Timestamp(doc["effective_from"])
        stops = pd.Timestamp(replaced[doc["doc_id"]]) if doc["doc_id"] in replaced else (
            pd.Timestamp(doc["effective_to"]) + pd.Timedelta(days=1) if doc["effective_to"] else None)
        if begins > end or (stops is not None and stops < start):
            continue
        covers = any(begins <= p and (stops is None or p < stops) for p in points["date"])
        name = {"policy": f"Policy Revision {doc['doc_id'][-1]}", "local_exception": "Alexandria exception"}.get(doc["kind"], "IT hardware memo")
        last_day = "no end date" if stops is None else show_date(str((stops - pd.Timedelta(days=1)).date()))
        bars.append({"row": name, "from": max(begins, start), "to": min(stops, end) if stops is not None else end,
                     "covers": covers, "First day": show_date(doc["effective_from"]), "Last day": last_day})
    bars = pd.DataFrame(bars)
    order = [*points["row"], *bars["row"]]
    y = alt.Y("row:N", sort=order, title=None, axis=alt.Axis(ticks=False, domain=False, labelLimit=180, labelPadding=10))
    scale = alt.Scale(domain=[start, end])
    height = 36 * len(order) + 30
    x_axis = alt.Axis(title=None, format="%b %Y", tickCount="month", grid=False, labelOverlap=True)
    chart = alt.layer(
        alt.Chart(bars).mark_bar(size=14, cornerRadius=4).encode(
            x=alt.X("from:T", scale=scale, axis=x_axis), x2="to:T", y=y,
            color=alt.condition("datum.covers", alt.value("#257de0"), alt.value("#c9ced6")),
            tooltip=["row:N", "First day:N", "Last day:N"]),
        alt.Chart(points).mark_rule(color="#14233b", strokeDash=[3, 3], opacity=0.5, clip=True).encode(
            x=alt.X("date:T", scale=scale), y=y, y2=alt.value(height)),
        alt.Chart(points).mark_point(size=90, filled=True, color="#14233b", opacity=1).encode(
            x=alt.X("date:T", scale=scale), y=y, tooltip=["row:N", "label:N"]),
        alt.Chart(points).mark_text(align="left", dx=10, color="#14233b", fontSize=12).encode(
            x=alt.X("date:T", scale=scale), y=y, text="label:N"),
    ).properties(height=height).configure_view(stroke=None)
    st.altair_chart(chart, width="stretch")
    st.caption("Blue documents are in effect on at least one of the possible dates. Grey ones are not.")


def show_readings(decision):
    st.dataframe(pd.DataFrame([{
        "Date that decides": BASIS[r["date_basis"]].capitalize(),
        "Date": show_date(r["date"]),
        "Memo": r["memo_authority"].capitalize(),
        "Route": show_route(r["route"]),
        "Clauses used": ", ".join(r["rules_used"]),
    } for r in decision["readings"]]), hide_index=True, width="stretch")


def show_rejected(data, decision):
    reasons = {}
    for r in decision["readings"]:
        for rule, reason in r["rules_rejected"].items():
            where = f"{BASIS[r['date_basis']].capitalize()}, memo {r['memo_authority']}"
            reasons.setdefault((rule, reason), []).append(where)
    total = len(decision["readings"])
    st.dataframe(pd.DataFrame([{
        "Clause": rule,
        "Why it was not used": reason[0].upper() + reason[1:],
        "In which readings": "All" if len(where) == total else "; ".join(where),
        "Text": data["clauses"][rule],
    } for (rule, reason), where in sorted(reasons.items())]), hide_index=True, width="stretch")


def show_decision(data, decision, settings):
    request = decision["request"]
    label, color, icon = STATUS[decision["status"]]
    st.subheader(decision["title"], anchor=False)
    st.badge(label, color=color, icon=icon)
    values = [e["amount"] for e in request["events"] if "amount" in e]
    value = " → ".join(f"{v:,}" for v in values)
    facts = [f"{request['currency']} {value}", CATEGORIES[request["category"]], request["site"]]
    if request["urgent"]:
        facts.append("Urgent")
    st.markdown(" · ".join(facts))
    st.caption(" · ".join(f"{e['type'].capitalize()} {show_date(e['date'])}" for e in request["events"]))

    if decision["status"] == "decided":
        with st.container(border=True):
            st.caption("Approval route")
            st.markdown(f"#### {show_route(decision['route'])}")
    elif decision["status"] == "disputed":
        routes = list(dict.fromkeys(tuple(r["route"]) for r in decision["readings"]))
        for column, route in zip(st.columns(len(routes)), routes):
            with column.container(border=True, height="stretch"):
                st.caption("Possible route")
                st.markdown(f"#### {show_route(route)}")
                for line in conditions(decision["readings"], list(route)):
                    st.markdown(f"- {line}")
    if decision["needs_answer"]:
        st.warning("**A person needs to answer**\n\n" + "\n".join(f"- {q['text']}" for q in decision["needs_answer"]))
    for note in decision["notes"]:
        st.info(note.replace("the as_of date", "the review date"))

    names = ["Citations"]
    if decision["readings"]:
        names += ["Timeline", "All readings", "Rules not used"]
    tabs = st.tabs([*names, "Full record"])
    with tabs[0]:
        show_citations(data, decision)
    if decision["readings"]:
        with tabs[1]:
            show_timeline(data, decision)
        with tabs[2]:
            show_readings(decision)
        with tabs[3]:
            show_rejected(data, decision)
    with tabs[-1]:
        record = {"settings": settings, "input_hashes": data["input_hashes"], "decision": decision}
        st.download_button("Download record", json.dumps(record, indent=2), icon=":material/download:",
                           file_name=f"{decision['request_id']}.json", mime="application/json")
        st.json(record, expanded=1)


def current_settings(data):
    return {"as_of": data["settings"]["as_of"], "date_basis": st.session_state.date_basis,
            "memo_authority": st.session_state.memo_authority, "policy_edit_applied": st.session_state.with_edit}


# Pages

def requests_page():
    settings_sidebar()
    data = engine.load(st.session_state.with_edit)
    settings = current_settings(data)
    decisions = [engine.review(data, r, settings["date_basis"], settings["memo_authority"]) for r in data["requests"]]
    st.title("Purchase requests", anchor=False)

    def option(status):
        if status == "all":
            return f"All {len(decisions)}"
        return f"{STATUS[status][0]} {sum(d['status'] == status for d in decisions)}"

    chosen = st.segmented_control("Show", ["all", *STATUS], format_func=option, key="status_filter",
                                  label_visibility="collapsed") or "all"
    visible = [d for d in decisions if chosen in ("all", d["status"])]
    left, right = st.columns([2, 3], gap="large")
    with left:
        table = pd.DataFrame([{"Request": d["request_id"], "Result": STATUS[d["status"]][0], "Title": d["title"]} for d in visible],
                             columns=["Request", "Result", "Title"])
        picked = st.dataframe(table, hide_index=True, width="stretch", height=640, on_select="rerun",
                              selection_mode="single-row", key=f"table_{chosen}",
                              column_config={"Request": st.column_config.TextColumn(width=65),
                                             "Result": st.column_config.TextColumn(width=75)})
        st.caption("Select a row to see its decision.")
    rows = picked.selection.rows
    if rows and rows[0] < len(visible):
        st.query_params["request"] = visible[rows[0]]["request_id"]
    wanted = st.query_params.get("request", DEFAULT_REQUEST)
    decision = next((d for d in visible if d["request_id"] == wanted), visible[0] if visible else None)
    with right:
        if decision:
            st.caption(decision["request_id"])
            show_decision(data, decision, settings)
        else:
            st.info("No requests have this result under the current settings.")


def try_page():
    settings_sidebar()
    data = engine.load(st.session_state.with_edit)
    settings = current_settings(data)
    limit = date.fromisoformat(settings["as_of"])
    st.title("Try a request", anchor=False)
    left, right = st.columns([2, 3], gap="large")
    with left:
        amount = st.number_input("Value", min_value=1, value=60000, step=5000)
        currency = st.selectbox("Currency", ["EGP", "USD"])
        category = st.selectbox("Category", list(CATEGORIES), index=2, format_func=CATEGORIES.get)
        site = st.selectbox("Site", SITES)
        urgent = st.checkbox("Urgent")
        submitted = st.date_input("Submitted", date(2025, 8, 28), max_value=limit)
        events = [{"type": "submitted", "date": submitted.isoformat(), "amount": amount}]
        if st.checkbox("The value was amended"):
            changed = st.date_input("Amended", max(submitted, date(2025, 9, 5)), max_value=limit)
            events.append({"type": "amended", "date": changed.isoformat(),
                           "amount": st.number_input("New value", min_value=1, value=70000, step=5000)})
        if st.checkbox("It has been approved", value=True):
            approved = st.date_input("Approved", max(submitted, date(2025, 9, 16)), max_value=limit)
            events.append({"type": "approved", "date": approved.isoformat()})
    with right:
        if any(e["date"] < events[0]["date"] for e in events):
            st.error("Amendment and approval dates must be on or after the submission date.")
            return
        # A same-day amendment is taken to come before the approval.
        events.sort(key=lambda e: e["date"])
        request = {"request_id": "TRIAL", "title": "Your request", "site": site, "category": category,
                   "urgent": urgent, "currency": currency, "events": events}
        show_decision(data, engine.review(data, request, settings["date_basis"], settings["memo_authority"]), settings)


COMPARISONS = {
    "Policy edit": ("Before the edit", "After the edit", {}, {"with_edit": True},
                    "Revision 3 lowers the clause 2.2 limit from EGP 150,000 to EGP 120,000 from 1 February 2026."),
    "Deciding date": ("Submission date", "Approval date", {"date_basis": "submitted"}, {"date_basis": "approved"},
                      "The same requests, with the team choosing one date or the other. The memo stays unsettled."),
    "Memo authority": ("Advice only", "Binding", {"memo_authority": "advisory"}, {"memo_authority": "binding"},
                       "The same requests, with the memo read as advice or as policy. The deciding date stays unsettled."),
    "First version": ("First version", "Current version", {"conclude": engine.conclude_by_rules}, {},
                      "The first version called a dispute whenever the readings used different clauses. "
                      "The current one does so only when the routes differ."),
}


def marked_changes(old, new):
    """The new clause text with changed words marked."""
    a, b = old.split(), new.split()
    out = []
    for kind, _, _, start, stop in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if stop > start:
            words = " ".join(b[start:stop])
            out.append(words if kind == "equal" else f":orange-background[{words}]")
    return " ".join(out)


def compare_page():
    st.title("Comparisons", anchor=False)
    choice = st.segmented_control("Compare", list(COMPARISONS), default="Policy edit", key="comparison",
                                  label_visibility="collapsed") or "Policy edit"
    left_name, right_name, left_args, right_args, text = COMPARISONS[choice]
    st.markdown(text)
    # These runs always start with both questions unsettled.
    open_questions = {"date_basis": "unsettled", "memo_authority": "unsettled"}
    before = review.run(**{**open_questions, **left_args})
    after = review.run(**{**open_questions, **right_args})
    changed, evidence_only, same = review.compare(before, after)
    for column, name, number in zip(st.columns(3), ("Outcome changed", "Only the evidence changed", "No change"),
                                    (len(changed), len(evidence_only), len(same))):
        column.metric(name, number, border=True)

    def cell(decision):
        if decision["status"] == "decided":
            return show_route(decision["route"])
        needs = {"date_basis": "deciding date", "memo_authority": "memo authority"}
        why = [needs.get(q["question"], q["question"].replace("_", " ")) for q in decision["needs_answer"]]
        return f"{STATUS[decision['status']][0]}: {' and '.join(why) or 'no question identified'}"

    if changed:
        st.dataframe(pd.DataFrame([{"Request": old["request_id"], "Title": old["title"],
                                    left_name: cell(old), right_name: cell(new)} for old, new in changed]),
                     hide_index=True, width="stretch")
    st.markdown(f"**Only the evidence changed:** {', '.join(evidence_only) or 'none'}")
    st.markdown(f"**No change:** {', '.join(same)}")

    if choice == "Policy edit":
        st.subheader("What the edit changed", anchor=False)
        clauses = engine.load(True)["clauses"]
        for number in ("2.2", "2.3"):
            old, new = clauses[f"POL-PROC-r2:{number}"], clauses[f"POL-PROC-r3:{number}"]
            for column, name, body in zip(st.columns(2), ("Revision 2", "Revision 3"), (old, marked_changes(old, new))):
                with column.container(border=True, height="stretch"):
                    st.caption(f"{name}, clause {number}")
                    st.markdown(body)


def documents_page():
    st.title("Documents", anchor=False)
    docs = engine.load(True)["documents"]
    doc = st.selectbox("Document", docs, format_func=doc_title)
    if doc["authority"] == "unsettled":
        st.warning(f"The authority of this document is not settled. {doc['note']}", icon=":material/gavel:")
    if doc["doc_id"] == "POL-PROC-r3":
        st.info("This revision is the policy edit. It applies only when it is switched on.")
    with st.container(border=True):
        st.markdown(highlighted(doc, None))


def start_state():
    defaults = {"date_basis": "unsettled", "memo_authority": "unsettled", "with_edit": False, "status_filter": "all"}
    for key, value in defaults.items():
        # Writing the value back keeps it when moving between pages.
        st.session_state[key] = st.session_state.get(key, value)


def main():
    st.set_page_config(page_title="Procurement approval review", page_icon=":material/fact_check:", layout="wide")
    start_state()
    page = st.navigation({"Procurement approval review": [
        st.Page(requests_page, title="Requests", icon=":material/list_alt:", url_path="requests", default=True),
        st.Page(compare_page, title="Comparisons", icon=":material/compare_arrows:", url_path="comparisons"),
        st.Page(try_page, title="Try a request", icon=":material/edit_note:", url_path="try"),
        st.Page(documents_page, title="Documents", icon=":material/description:", url_path="documents"),
    ]})
    with st.sidebar:
        st.caption("All companies, people, amounts and policies are invented.")
    try:
        page.run()
    except engine.DataError as error:
        st.error(f"The input files disagree, so no decision is shown. {error}")


if __name__ == "__main__":
    main()
