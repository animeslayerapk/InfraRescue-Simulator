import html
import json
from datetime import datetime, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="InfraRescue | Incident Lab", page_icon="🛟", layout="wide")
st.markdown("""
<style>
.stApp{background:radial-gradient(ellipse at top left,#14213c 0%,#0b1020 55%);color:#e5edf8}
.block-container{padding-top:1.4rem;max-width:1450px}
[data-testid="stSidebar"]{background:#0d1527;border-right:1px solid #25324a}
.ir-eyebrow{color:#7dd3fc;text-transform:uppercase;letter-spacing:.16em;font-size:.76rem;font-weight:800}
.ir-title{font-size:2.5rem;line-height:1.08;font-weight:850;letter-spacing:-.04em;color:#f8fafc;margin:.25rem 0 .55rem}
.ir-subtitle{color:#a9b8d0;font-size:1.02rem;max-width:850px}
.ir-panel{background:linear-gradient(145deg,rgba(21,32,54,.96),rgba(14,23,41,.96));border:1px solid #263651;border-radius:16px;padding:18px 20px}
.ir-terminal{height:250px;overflow:auto;background:#080d18;border:1px solid #263651;border-radius:10px;padding:12px 14px;color:#cde7ff;font: .88rem/1.55 ui-monospace,SFMono-Regular,Consolas,monospace;white-space:pre-wrap}
.ir-terminal pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}
div.stButton>button{border-radius:10px;font-weight:700;min-height:2.6rem}
[data-testid="stMetric"]{background:rgba(17,26,46,.75);border:1px solid #25324a;border-radius:12px;padding:12px 15px}
hr{border-color:#25324a}
</style>
""", unsafe_allow_html=True)

SCENARIOS = {
"01 · API outage": {
"title":"API outage: database connection pool exhausted","severity":"SEV-2","summary":"Requests are timing out even though API processes are still running.","impacted":"Database",
"root":"The database connection pool is exhausted. API workers are waiting for connections and the request queue is backing up.",
"fix":"Drain stuck requests, recycle API workers, and restore the safe database pool limit",
"wrong":["Restart the DNS resolver","Increase the API timeout to hide errors","Clear the application log partition"],
"symptoms":["API p95 latency is elevated","Database connection usage is at its limit","DNS resolution is healthy"],
"logs":"ERROR api.pool: acquire connection timed out after 3000ms\nWARN api.request: queue depth rising (184 pending)\nINFO db.pool: active=40 idle=0 max=40",
"db":"CRITICAL connection pool saturated: 40 active / 40 max. New sessions are waiting.",
"dns":"OK api.internal resolves to 10.0.2.14. Resolver latency: 4 ms.","disk":"OK /var/log at 42% capacity.","cpu":"WARN API CPU 71%; elevated but not the primary bottleneck.",
"recovery":"API workers recycled, stale requests drained, and the database pool restored to its safe configured limit."},
"02 · DNS failure": {
"title":"Service outage: stale DNS record","severity":"SEV-2","summary":"Users cannot reach the API after a recent service migration.","impacted":"DNS",
"root":"The internal DNS record still points to a retired API address, so clients connect to a dead endpoint.",
"fix":"Restore the API A record to the active endpoint and flush the stale resolver cache",
"wrong":["Restart the database connection pool","Increase API worker count","Delete old application logs"],
"symptoms":["API hostname resolves to a retired IP","Direct connection to the active endpoint succeeds","Database health is normal"],
"logs":"ERROR gateway.upstream: connect 10.0.1.9:443 failed (connection refused)\nWARN dns.cache: api.internal TTL remaining 812s\nINFO deploy: active endpoint is 10.0.2.14",
"db":"OK Database accepts connections. Pool utilization: 38%.","dns":"CRITICAL api.internal resolves to 10.0.1.9 (retired). Expected 10.0.2.14.",
"disk":"OK /var/log at 38% capacity.","cpu":"OK API CPU 32%. No CPU saturation.",
"recovery":"The internal A record now points to 10.0.2.14 and stale resolver cache entries have been flushed."},
"03 · Disk pressure": {
"title":"Application degraded: log partition is full","severity":"SEV-3","summary":"The API is intermittently failing to write temporary files and audit events.","impacted":"API",
"root":"Unrotated debug logs have filled the application log partition. Writes are failing and dependent services are degrading.",
"fix":"Rotate and compress logs, remove verified old archives, then verify free space",
"wrong":["Restart DNS and flush its cache","Increase the database connection pool","Disable all audit logging permanently"],
"symptoms":["Log partition is at 100%","Application reports write errors","CPU and database metrics are normal"],
"logs":"ERROR filesystem: no space left on device (/var/log/app.log)\nWARN logrotate: last successful rotation 9 days ago\nINFO audit: append failed; retry queued",
"db":"OK Database accepts connections. Pool utilization: 24%.","dns":"OK api.internal resolves to 10.0.2.14. Resolver latency: 5 ms.",
"disk":"CRITICAL /var/log at 100%. app.log and debug archives account for 91% of usage.","cpu":"OK API CPU 28%. No CPU saturation.",
"recovery":"Logs rotated and compressed, verified old archives removed, and /var/log returned to 36% capacity."},
"04 · CPU saturation": {
"title":"Latency spike: runaway background worker","severity":"SEV-2","summary":"API latency has spiked and health checks are intermittently timing out.","impacted":"API",
"root":"A recently deployed background job is retrying in a tight loop and consuming nearly all CPU on the API node.",
"fix":"Stop the runaway job, roll back the triggering release, and verify CPU recovery",
"wrong":["Flush the healthy DNS cache","Delete database records to reduce load","Disable monitoring alerts"],
"symptoms":["API node CPU is at 99%","One worker PID is consuming most CPU","Database and DNS remain healthy"],
"logs":"WARN node.cpu: utilization 99% for 6m\nERROR worker-7: retry loop detected (attempt=18422)\nINFO deploy: release rel-2026.12.18-3 started 8m ago",
"db":"OK Database CPU 31%. Pool utilization: 42%.","dns":"OK api.internal resolves to 10.0.2.14. Resolver latency: 4 ms.",
"disk":"OK /var/log at 46% capacity.","cpu":"CRITICAL API node CPU 99%. worker-7 is using 88% CPU in a retry loop.",
"recovery":"Runaway worker stopped, triggering release rolled back, and API CPU returned to a healthy 34%."}
}
HELP_TEXT = """Available simulated diagnostic commands:
help | status | topology | logs api | check db | check dns | check disk | check cpu
No real machine is accessed."""

def reset_case(key):
    st.session_state.active_case = key
    st.session_state.resolved = False
    st.session_state.failed_fixes = 0
    st.session_state.last_remediation_failed = False
    st.session_state.commands_run = 0
    st.session_state.timeline = [{"time":datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),"event":"Incident opened","detail":SCENARIOS[key]["title"],"result":"Investigating"}]
    st.session_state.terminal = [("system","InfraRescue shell ready. Type help to see supported commands.")]

def record(event, detail, result):
    st.session_state.timeline.append({"time":datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),"event":event,"detail":detail,"result":result})

def on_scenario_change():
    """Reset scenario state before Streamlit rerenders the page."""
    reset_case(st.session_state.scenario_picker)

def submit_diagnostic_command():
    """Apply terminal input in the form callback, before the page reruns."""
    raw = st.session_state.get("command_input", "")
    if not raw.strip():
        return
    case = SCENARIOS[st.session_state.active_case]
    output = run_command(raw, case)
    st.session_state.commands_run += 1
    st.session_state.terminal.extend([("command", raw.strip()), ("output", output)])
    record("Diagnostic command", raw.strip(), "Evidence collected")

def apply_remediation():
    """Apply the selected training action before Streamlit rerenders the metrics."""
    case = SCENARIOS[st.session_state.active_case]
    choice = st.session_state.get(f"fix_{st.session_state.active_case}", case["fix"])
    if choice == case["fix"]:
        st.session_state.resolved = True
        st.session_state.last_remediation_failed = False
        record("Remediation applied", choice, "Successful")
        st.session_state.terminal.append(("system", "SUCCESS: remediation applied. Run status to verify recovery."))
    else:
        st.session_state.failed_fixes += 1
        st.session_state.last_remediation_failed = True
        record("Remediation attempted", choice, "Ineffective — incident remains active")
        st.session_state.terminal.append(("system", "NO CHANGE: action did not address the evidence. Re-check diagnostics."))

def health_map(case):
    if st.session_state.resolved:
        return {x:"Healthy" for x in ["DNS","Load Balancer","API","Database","Cache"]}
    if case["impacted"]=="DNS":
        return {"DNS":"Critical","Load Balancer":"Degraded","API":"Unreachable","Database":"Healthy","Cache":"Healthy"}
    if case["impacted"]=="Database":
        return {"DNS":"Healthy","Load Balancer":"Healthy","API":"Degraded","Database":"Critical","Cache":"Healthy"}
    return {"DNS":"Healthy","Load Balancer":"Healthy","API":"Critical" if "CPU" in case["title"] else "Degraded","Database":"Healthy","Cache":"Healthy"}

def normalize_command(raw):
    """Normalize whitespace and common terminal typos before command dispatch."""
    cmd=" ".join(str(raw).lower().strip().split())
    aliases={
        "logos api":"logs api", "log api":"logs api", "api logs":"logs api",
        "logs-api":"logs api", "logs_api":"logs api", "logsapi":"logs api",
        "check database":"check db", "database check":"check db",
        "check dns ":"check dns", "check disk space":"check disk",
        "check cpu usage":"check cpu", "show status":"status",
        "show topology":"topology", "commands":"help",
    }
    return aliases.get(cmd,cmd)

SUPPORTED_COMMANDS={"help","?","status","topology","logs api","logs","journalctl","check db","db","check database","check dns","dns","nslookup api.internal","check disk","disk","df -h","check cpu","cpu","top"}

def run_command(raw, case):
    cmd=normalize_command(raw)
    if cmd in ("help","?"): return HELP_TEXT
    if cmd=="status":
        return "ALL SYSTEMS OPERATIONAL. All simulated services are healthy." if st.session_state.resolved else f"INCIDENT ACTIVE — {case['severity']}. {case['summary']}"
    if cmd=="topology": return "client -> internal DNS -> load balancer -> API workers -> database / cache"
    if cmd in ("logs api","logs","journalctl"): return case["recovery"] if st.session_state.resolved else case["logs"]
    if cmd in ("check db","db","check database"): return "OK Database connections healthy after remediation." if st.session_state.resolved else case["db"]
    if cmd in ("check dns","dns","nslookup api.internal"): return "OK api.internal resolves to active endpoint 10.0.2.14." if st.session_state.resolved else case["dns"]
    if cmd in ("check disk","disk","df -h"): return "OK /var/log at 36% capacity after remediation." if st.session_state.resolved and case["title"].startswith("Application degraded") else case["disk"]
    if cmd in ("check cpu","cpu","top"): return "OK API CPU 34%; no runaway worker detected." if st.session_state.resolved and case["title"].startswith("Latency spike") else case["cpu"]
    return f"Command not recognized: {raw}. Type help for supported commands."

if "active_case" not in st.session_state: reset_case("01 · API outage")
with st.sidebar:
    st.markdown("## 🛟 InfraRescue")
    st.caption("INCIDENT RESPONSE LAB")
    st.selectbox("Training incident",list(SCENARIOS),key="scenario_picker",on_change=on_scenario_change)
    st.markdown("---")
    st.markdown("**Mission objectives**")
    st.markdown("1. Inspect service health\n2. Gather evidence\n3. Identify root cause\n4. Apply remediation\n5. Verify recovery")
    if st.button("↻ Reset incident",use_container_width=True):
        # Streamlit already reruns after a button interaction; avoid a nested
        # explicit rerun, which can race with the terminal's React DOM updates.
        reset_case(st.session_state.active_case)
    st.caption("Training simulation only. No real servers are contacted.")

case=SCENARIOS[st.session_state.active_case]
health=health_map(case)
st.markdown('<div class="ir-eyebrow">OPERATIONS CENTER / INCIDENT TRAINING</div>',unsafe_allow_html=True)
st.markdown('<div class="ir-title">Infrastructure Incident Lab</div>',unsafe_allow_html=True)
st.markdown('<div class="ir-subtitle">Investigate service failures, gather diagnostic evidence, choose a remediation, and verify recovery.</div>',unsafe_allow_html=True)
st.markdown(f"### {case['title']}")
st.write(case["summary"])
a,b,c,d=st.columns(4)
health_percent=round(sum(state=="Healthy" for state in health.values())/len(health)*100)
a.metric("Service health",f"{health_percent}%","Recovered" if st.session_state.resolved else "Incident active",delta_color="normal" if st.session_state.resolved else "inverse")
b.metric("Commands run",st.session_state.commands_run)
c.metric("Failed remediations",st.session_state.failed_fixes)
score=max(0,100-st.session_state.failed_fixes*15)
d.metric("Response score",f"{score}/100")

left,right=st.columns([1.3,1],gap="large")
with left:
    st.markdown("### Live infrastructure map")
    pos={"Client":(0.5,2.5),"DNS":(2,2.5),"Load Balancer":(3.5,2.5),"API":(5,2.5),"Database":(6.5,3.3),"Cache":(6.5,1.7)}
    edges=[("Client","DNS"),("DNS","Load Balancer"),("Load Balancer","API"),("API","Database"),("API","Cache")]
    fig=go.Figure()
    for u,v in edges:
        fig.add_trace(go.Scatter(x=[pos[u][0],pos[v][0]],y=[pos[u][1],pos[v][1]],mode="lines",line=dict(color="#3a4c68",width=3),hoverinfo="skip",showlegend=False))
    names=list(pos); statuses=["Healthy" if n=="Client" else health.get(n,"Healthy") for n in names]
    colors=["#f05252" if s=="Critical" else "#f59e0b" if s in ("Degraded","Unreachable") else "#34d399" for s in statuses]
    fig.add_trace(go.Scatter(x=[pos[n][0] for n in names],y=[pos[n][1] for n in names],mode="markers+text",text=names,textposition="bottom center",textfont=dict(color="#e5edf8",size=11),marker=dict(size=32,color=colors,line=dict(color="#dbeafe",width=1.5)),customdata=statuses,hovertemplate="<b>%{text}</b><br>Status: %{customdata}<extra></extra>",showlegend=False))
    fig.update_layout(height=300,margin=dict(l=5,r=5,t=5,b=35),paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",xaxis=dict(visible=False,range=[0,7.3]),yaxis=dict(visible=False,range=[1.1,4]),font=dict(color="#e5edf8"))
    st.plotly_chart(fig,use_container_width=True)
    cols=st.columns(5)
    for col,name in zip(cols,["DNS","Load Balancer","API","Database","Cache"]):
        state=health[name]; icon="🟢" if state=="Healthy" else "🔴" if state=="Critical" else "🟠"
        col.markdown(f"**{icon} {name}**"); col.caption(state)
with right:
    st.markdown("### Incident brief")
    st.markdown('<div class="ir-panel">',unsafe_allow_html=True)
    st.markdown("**Observed symptoms**")
    for symptom in case["symptoms"]: st.markdown(f"- {symptom}")
    st.markdown("**Your task**")
    st.write("Use diagnostic evidence to identify the root cause before applying a fix.")
    if st.session_state.resolved: st.success("Recovery verified. All simulated services are healthy.")
    else: st.warning("Incident active. Gather evidence before remediation.")
    st.markdown("</div>",unsafe_allow_html=True)

st.markdown("---")
term,fix=st.columns([1.1,1],gap="large")
with term:
    st.markdown("### Diagnostic terminal")
    with st.form("terminal_form",clear_on_submit=True):
        st.text_input("Command",placeholder="e.g. check db",label_visibility="collapsed",key="command_input")
        st.form_submit_button("▶ Run command",use_container_width=True,on_click=submit_diagnostic_command)
    # Render the transcript as one stable component instead of repeatedly
    # mounting/unmounting mixed Markdown, code, and caption elements. This
    # avoids a Streamlit/React DOM removeChild race during reruns.
    transcript_lines = []
    for kind, txt in st.session_state.terminal[-12:]:
        if kind == "command":
            transcript_lines.append(f"$ {txt}")
        elif kind == "output":
            transcript_lines.append(txt)
        else:
            transcript_lines.append(f"[system] {txt}")
    # Keep the terminal as one HTML-backed Markdown node. Streamlit's
    # code widget has triggered a React removeChild race on reset in the live app.
    transcript_html = html.escape("\n\n".join(transcript_lines))
    st.markdown(f'<div class="ir-terminal"><pre>{transcript_html}</pre></div>', unsafe_allow_html=True)
    st.caption("Try: status, logs api (also accepts common typos), check db, check dns, check disk, check cpu, topology, help.")
with fix:
    st.markdown("### Remediation console")
    st.write("Choose the action that addresses the root cause.")
    options=[case["fix"]]+case["wrong"]
    choice=st.selectbox("Remediation action",options,key=f"fix_{st.session_state.active_case}")
    st.button("Apply remediation",type="primary",use_container_width=True,disabled=st.session_state.resolved,on_click=apply_remediation)
    if st.session_state.last_remediation_failed and not st.session_state.resolved:
        st.error("That action does not address the observed root cause. Review the evidence and try again.")
    if st.session_state.resolved:
        st.success("Incident resolved")
        st.write(case["recovery"])
        st.write(f"Final response score: **{score}/100**")
    else: st.info("Tip: compare the failing component with symptoms and logs before choosing a fix.")

t1,t2,t3=st.tabs(["Incident timeline","Root-cause notes","Export report"])
with t1: st.dataframe(pd.DataFrame(st.session_state.timeline),use_container_width=True,hide_index=True)
with t2:
    if st.session_state.resolved:
        st.markdown("**Confirmed root cause**"); st.write(case["root"])
        st.markdown("**Remediation performed**"); st.write(case["fix"])
        st.markdown("**Recovery verification**"); st.write(case["recovery"])
    else: st.write("Root-cause details are revealed after successful recovery. Investigate the system first.")
with t3:
    report={"application":"InfraRescue Incident Lab","scenario":st.session_state.active_case,"incident_title":case["title"],"severity":case["severity"],"resolved":st.session_state.resolved,"root_cause":case["root"] if st.session_state.resolved else "Not confirmed","remediation":case["fix"] if st.session_state.resolved else "Not applied","commands_run":st.session_state.commands_run,"failed_remediations":st.session_state.failed_fixes,"response_score":score,"timeline":st.session_state.timeline}
    st.download_button("Download incident report (JSON)",json.dumps(report,indent=2).encode(),file_name="infrarescue_report.json",mime="application/json",use_container_width=True)
    st.download_button("Download timeline (CSV)",pd.DataFrame(st.session_state.timeline).to_csv(index=False).encode(),file_name="infrarescue_timeline.csv",mime="text/csv",use_container_width=True)
st.caption("InfraRescue is an educational simulator. Commands and metrics are scenario-defined; no real hosts are scanned, changed, or contacted.")
