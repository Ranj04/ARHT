"""ARHT -- Resilient Hospitality Agent | Streamlit dashboard ("Nightdesk").

A hushed after-hours hotel front desk (ink + brass) on the left, paired with an
amber phosphor ops-terminal for live system events on the right. The duality --
concierge elegance meets resilient-ops -- mirrors the architecture: a graceful
guest experience backed by a gateway/MCP stack that catches failures in the open.

Functional wiring (chat_with_agent, session_state, log classifier) is unchanged;
this module is presentation over the same resilient pipeline.

Run with:  streamlit run app.py
"""

from __future__ import annotations

import html
import os
from datetime import datetime

# Load .env at the very top, BEFORE importing the agent (its OpenAI client reads
# the gateway env vars at import time).
from dotenv import load_dotenv

load_dotenv()
load_dotenv(os.path.join(os.path.dirname(__file__), "doc", ".env"))

import streamlit as st  # noqa: E402 -- must import after load_dotenv

from src.agent import chat_with_agent  # noqa: E402

SYSTEM_PROMPT = (
    "You are ARHT, the resilient night concierge at a grand hotel. You look up "
    "reservations and process refunds using the available tools. Be warm, "
    "composed, and concise. If a tool reports the PMS is offline or returns an "
    "error, never show the raw error -- apologize gracefully and reassure the "
    "guest their request has been safely queued."
)


# ---------------------------------------------------------------------------
# Theme
# ---------------------------------------------------------------------------
THEME_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,400;0,9..144,600;0,9..144,900;1,9..144,400&family=Hanken+Grotesk:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap');

:root{
  --ink-900:#080c0b; --ink-800:#0b110f; --ink-700:#101a16;
  --panel:#0e1714; --panel-2:#0b1310;
  --line:rgba(201,162,75,0.20);
  --brass:#c9a24b; --brass-hi:#f0d79b; --brass-lo:#8d6f2e;
  --cream:#ece3cf; --muted:#8f9a8f;
  --phosphor:#ffb454; --ok:#8fce93; --chaos:#ffb454; --danger:#ff6b6b;
  --teal:#2b6b5e;
}

/* strip Streamlit chrome */
[data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer {display:none !important;}
[data-testid="stHeader"]{background:transparent !important;}

.stApp{
  background:
    radial-gradient(1100px 760px at 10% -10%, rgba(201,162,75,0.10), transparent 58%),
    radial-gradient(980px 700px at 102% 112%, rgba(43,107,94,0.16), transparent 55%),
    linear-gradient(180deg,#090e0c 0%, #080c0b 100%);
  background-attachment:fixed;
  color:var(--cream);
  font-family:'Hanken Grotesk',sans-serif;
}
.stApp::before{                 /* faint dot-grid atmosphere */
  content:""; position:fixed; inset:0; pointer-events:none; z-index:0;
  background-image:radial-gradient(rgba(236,227,207,0.045) 1px, transparent 1px);
  background-size:22px 22px; mask-image:radial-gradient(circle at 50% 40%, #000 30%, transparent 85%);
}
.block-container{padding-top:2.2rem; padding-bottom:8rem; max-width:1180px; position:relative; z-index:1;}

/* ---- Masthead ---- */
.masthead{margin-bottom:1.1rem;}
.eyebrow{
  font-family:'IBM Plex Mono',monospace; font-size:.66rem; letter-spacing:.42em;
  color:var(--brass); text-transform:uppercase; opacity:.9;
  animation:rise .7s ease-out both;
}
.brand{
  font-family:'Fraunces',serif; font-weight:900; font-size:clamp(2.6rem,6.5vw,4.4rem);
  line-height:.92; letter-spacing:.02em; margin:.18rem 0 .1rem;
  background:linear-gradient(168deg,#f6e4b6 0%,#c9a24b 52%,#8d6f2e 100%);
  -webkit-background-clip:text; background-clip:text; color:transparent;
  animation:rise .8s ease-out .06s both;
}
.subtitle{
  font-family:'Fraunces',serif; font-style:italic; font-weight:400;
  font-size:clamp(1rem,1.6vw,1.18rem); color:var(--cream); opacity:.78;
  animation:rise .8s ease-out .12s both;
}
.statuspill{
  display:inline-flex; align-items:center; gap:.5rem; margin-top:.7rem;
  font-family:'IBM Plex Mono',monospace; font-size:.72rem; letter-spacing:.16em;
  text-transform:uppercase; color:var(--cream);
  border:1px solid var(--line); border-radius:999px; padding:.32rem .8rem;
  background:rgba(201,162,75,0.05); animation:rise .8s ease-out .18s both;
}
.statuspill .led{width:8px; height:8px; border-radius:50%; background:var(--ok);
  box-shadow:0 0 10px var(--ok); animation:pulse 2.4s ease-in-out infinite;}
.statuspill.off .led{background:var(--danger); box-shadow:0 0 10px var(--danger);}
.hr-brass{height:1px; margin:1.1rem 0 1.3rem;
  background:linear-gradient(90deg,transparent,var(--brass) 14%,var(--brass-lo) 60%,transparent);
  opacity:.5; animation:wipe .9s ease-out .2s both;}

/* ---- Panels ---- */
.panel-label{
  font-family:'IBM Plex Mono',monospace; font-size:.64rem; letter-spacing:.34em;
  text-transform:uppercase; color:var(--brass); margin:0 0 .55rem .15rem;
}
.convo{
  height:60vh; overflow-y:auto; padding:.35rem .55rem .35rem .15rem;
  display:flex; flex-direction:column; gap:1.05rem;
  animation:rise .8s ease-out .24s both;
}
.empty{
  margin:auto; text-align:center; color:var(--muted);
  font-family:'Fraunces',serif; font-style:italic; font-size:1.15rem; opacity:.7;
}
.bubble{max-width:86%; animation:fade .5s ease-out both;}
.bubble .who{
  font-family:'IBM Plex Mono',monospace; font-size:.6rem; letter-spacing:.26em;
  text-transform:uppercase; margin-bottom:.34rem; opacity:.85;
}
.bubble .msg{
  font-size:1rem; line-height:1.6; border-radius:14px; padding:.85rem 1.05rem;
  border:1px solid var(--line);
}
.bubble.arht{align-self:flex-start;}
.bubble.arht .who{color:var(--brass);}
.bubble.arht .msg{
  color:var(--cream);
  background:linear-gradient(160deg, rgba(201,162,75,0.10), rgba(14,23,20,0.85));
  border-color:rgba(201,162,75,0.30); border-top-left-radius:4px;
}
.bubble.guest{align-self:flex-end; text-align:right;}
.bubble.guest .who{color:var(--muted);}
.bubble.guest .msg{
  color:var(--cream); text-align:left;
  background:rgba(255,255,255,0.035); border-top-right-radius:4px;
}

/* ---- Terminal ---- */
.term{
  border:1px solid var(--line); border-radius:14px; overflow:hidden;
  background:linear-gradient(180deg,#0a0f0d,#070b0a);
  box-shadow:inset 0 0 60px rgba(255,180,84,0.05), 0 16px 40px rgba(0,0,0,0.45);
  animation:rise .8s ease-out .3s both; position:relative;
}
.term::after{                  /* CRT scanlines */
  content:""; position:absolute; inset:0; pointer-events:none;
  background:repeating-linear-gradient(0deg, rgba(255,180,84,0.05) 0 1px, transparent 1px 3px);
  opacity:.5; mix-blend-mode:overlay;
}
.term-head{
  display:flex; align-items:center; gap:.6rem; padding:.6rem .85rem;
  border-bottom:1px solid var(--line); background:rgba(255,180,84,0.04);
  font-family:'IBM Plex Mono',monospace; font-size:.62rem; letter-spacing:.2em;
  text-transform:uppercase; color:var(--phosphor);
}
.term-head .dots{display:flex; gap:.34rem;}
.term-head .dots i{width:9px; height:9px; border-radius:50%; display:block; opacity:.85;}
.term-head .dots i:nth-child(1){background:#ff6b6b;}
.term-head .dots i:nth-child(2){background:#ffb454;}
.term-head .dots i:nth-child(3){background:#8fce93;}
.term-head .live{margin-left:auto; display:inline-flex; align-items:center; gap:.4rem; color:var(--ok);}
.term-head .live b{width:7px;height:7px;border-radius:50%;background:var(--ok);
  box-shadow:0 0 8px var(--ok); animation:pulse 1.8s ease-in-out infinite; display:block;}
.feed{
  height:calc(60vh - 42px); overflow-y:auto; padding:.7rem .85rem 1rem;
  font-family:'IBM Plex Mono',monospace; font-size:.78rem; line-height:1.45;
}
.logline{display:flex; gap:.6rem; padding:.18rem 0; animation:slide .45s ease-out both;}
.logline .t{color:var(--brass-lo); opacity:.85; flex:0 0 auto;}
.logline .m{color:var(--cream); opacity:.92;}
.logline.lvl-ok .m{color:var(--ok);}
.logline.lvl-chaos .m{color:var(--chaos); text-shadow:0 0 12px rgba(255,180,84,0.35);}
.logline.lvl-danger .m{color:var(--danger);}
.logline.prompt .m{color:var(--phosphor);}
.cursor{display:inline-block; width:8px; height:1.05em; background:var(--phosphor);
  margin-left:2px; vertical-align:-2px; animation:blink 1.05s steps(1) infinite;
  box-shadow:0 0 10px var(--phosphor);}

/* ---- Sidebar ---- */
[data-testid="stSidebar"]{
  background:linear-gradient(180deg,#0a100e,#080c0b); border-right:1px solid var(--line);
}
[data-testid="stSidebar"] *{color:var(--cream);}
.side-h{font-family:'IBM Plex Mono',monospace; font-size:.64rem; letter-spacing:.32em;
  text-transform:uppercase; color:var(--brass); margin-bottom:.3rem;}
.side-card{border:1px solid var(--line); border-radius:12px; padding:.8rem .9rem;
  background:rgba(201,162,75,0.05); margin-bottom:.9rem;}
.side-card .k{font-family:'IBM Plex Mono',monospace; font-size:.58rem; letter-spacing:.22em;
  text-transform:uppercase; color:var(--muted);}
.side-card .v{font-size:.86rem; color:var(--cream); word-break:break-all; margin-top:.2rem;}
.side-card .v.ok{color:var(--ok);} .side-card .v.bad{color:var(--danger);}
[data-testid="stSidebar"] .stButton button{
  width:100%; background:transparent; color:var(--brass); border:1px solid var(--line);
  border-radius:10px; font-family:'IBM Plex Mono',monospace; font-size:.7rem;
  letter-spacing:.14em; text-transform:uppercase; transition:all .2s ease;
}
[data-testid="stSidebar"] .stButton button:hover{
  background:rgba(201,162,75,0.12); border-color:var(--brass); color:var(--brass-hi);
}

/* ---- Chat input ---- */
[data-testid="stChatInput"]{
  background:rgba(10,16,14,0.92); border:1px solid var(--line); border-radius:14px;
  backdrop-filter:blur(8px);
}
[data-testid="stChatInput"] textarea{color:var(--cream)!important; font-family:'Hanken Grotesk',sans-serif;}
[data-testid="stChatInput"] textarea::placeholder{color:var(--muted)!important; font-style:italic;}
[data-testid="stBottomBlockContainer"]{background:transparent;}

/* ---- Scrollbars ---- */
.convo::-webkit-scrollbar,.feed::-webkit-scrollbar{width:7px;}
.convo::-webkit-scrollbar-thumb,.feed::-webkit-scrollbar-thumb{
  background:rgba(201,162,75,0.28); border-radius:4px;}
.convo::-webkit-scrollbar-track,.feed::-webkit-scrollbar-track{background:transparent;}

/* ---- Keyframes ---- */
@keyframes rise{from{opacity:0; transform:translateY(14px);} to{opacity:1; transform:none;}}
@keyframes fade{from{opacity:0;} to{opacity:1;}}
@keyframes slide{from{opacity:0; transform:translateX(-8px);} to{opacity:1; transform:none;}}
@keyframes wipe{from{opacity:0; transform:scaleX(.2); transform-origin:left;} to{opacity:.5; transform:none;}}
@keyframes pulse{0%,100%{opacity:1; transform:scale(1);} 50%{opacity:.45; transform:scale(.82);}}
@keyframes blink{0%,49%{opacity:1;} 50%,100%{opacity:0;}}
</style>
"""

LEVEL_GLYPH = {"ok": "▸", "chaos": "✦", "danger": "■", "info": "·"}


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
def add_log(msg: str, level: str = "info") -> None:
    st.session_state.logs.append(
        {"t": datetime.now().strftime("%H:%M:%S"), "m": msg, "lvl": level}
    )


def init_state() -> None:
    if "messages" not in st.session_state:
        st.session_state.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if "logs" not in st.session_state:
        st.session_state.logs = []
        add_log("ARHT nightdesk initialized · awaiting guests", "info")


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def render_masthead() -> None:
    connected = bool(os.getenv("TRUEFOUNDRY_GATEWAY_URL"))
    pill = (
        '<span class="statuspill"><span class="led"></span>Gateway Configured</span>'
        if connected
        else '<span class="statuspill off"><span class="led"></span>Gateway Not Configured</span>'
    )
    st.markdown(
        f"""
        <div class="masthead">
          <div class="eyebrow">TrueFoundry Gateway · AWS Bedrock · MCP Tools</div>
          <div class="brand">ARHT</div>
          <div class="subtitle">The resilient night concierge — composed when the system isn't.</div>
          {pill}
        </div>
        <div class="hr-brass"></div>
        """,
        unsafe_allow_html=True,
    )


def render_conversation(column) -> None:
    visible = [m for m in st.session_state.messages if m["role"] != "system"]
    with column:
        st.markdown('<div class="panel-label">The Front Desk</div>', unsafe_allow_html=True)
        if not visible:
            body = '<div class="empty">"Good evening. How may the front desk assist you?"</div>'
        else:
            rows = []
            for m in visible:
                role = "arht" if m["role"] == "assistant" else "guest"
                who = "✦ ARHT · Concierge" if role == "arht" else "Guest"
                text = html.escape(m["content"]).replace("\n", "<br>")
                rows.append(
                    f'<div class="bubble {role}"><div class="who">{who}</div>'
                    f'<div class="msg">{text}</div></div>'
                )
            body = "".join(rows)
        st.markdown(f'<div class="convo">{body}</div>', unsafe_allow_html=True)


def render_terminal(column) -> None:
    with column:
        st.markdown('<div class="panel-label">System Telemetry</div>', unsafe_allow_html=True)
        lines = [
            '<div class="logline prompt"><span class="t">&gt;</span>'
            '<span class="m">tailing gateway · guardrail · chaos events<span class="cursor"></span></span></div>'
        ]
        for rec in reversed(st.session_state.logs[-120:]):  # newest first
            glyph = LEVEL_GLYPH.get(rec["lvl"], "·")
            msg = html.escape(rec["m"])
            lines.append(
                f'<div class="logline lvl-{rec["lvl"]}"><span class="t">{rec["t"]}</span>'
                f'<span class="m">{glyph} {msg}</span></div>'
            )
        feed = "".join(lines)
        st.markdown(
            f'<div class="term"><div class="term-head">'
            f'<span class="dots"><i></i><i></i><i></i></span>SYSTEM · TRUEFOUNDRY GATEWAY'
            f'<span class="live"><b></b>LIVE</span></div>'
            f'<div class="feed">{feed}</div></div>',
            unsafe_allow_html=True,
        )


def render_sidebar() -> None:
    with st.sidebar:
        st.markdown('<div class="side-h">Concierge Console</div>', unsafe_allow_html=True)
        url = os.getenv("TRUEFOUNDRY_GATEWAY_URL")
        status = ('<div class="v ok">● Connected</div>' if url
                  else '<div class="v bad">● Disconnected</div>')
        host = (url.split("//")[-1].split("/")[0] if url else "set TRUEFOUNDRY_GATEWAY_URL")
        st.markdown(
            f'<div class="side-card"><div class="k">AI Gateway</div>{status}'
            f'<div class="v" style="opacity:.7;font-size:.74rem">{html.escape(host)}</div></div>'
            f'<div class="side-card"><div class="k">Model Route</div>'
            f'<div class="v">hospitality-triage-route</div>'
            f'<div class="v" style="opacity:.7;font-size:.74rem">Mistral Large → Llama 3 (fallback)</div></div>'
            f'<div class="side-card"><div class="k">PMS Tools (MCP)</div>'
            f'<div class="v">get_reservation · process_refund</div>'
            f'<div class="v" style="opacity:.7;font-size:.74rem">chaos monkey · 30% 500s</div></div>',
            unsafe_allow_html=True,
        )
        if st.button("Clear the desk"):
            st.session_state.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
            st.session_state.logs = []
            add_log("desk cleared · awaiting guests", "info")
            st.rerun()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    st.set_page_config(page_title="ARHT — Nightdesk", page_icon="🛎️", layout="wide")
    init_state()
    st.markdown(THEME_CSS, unsafe_allow_html=True)

    render_sidebar()
    render_masthead()

    col1, col2 = st.columns([2, 1], gap="large")
    render_conversation(col1)
    render_terminal(col2)

    prompt = st.chat_input("Ring the bell — ask about a reservation or request a refund…")
    if not prompt:
        return

    st.session_state.messages.append({"role": "user", "content": prompt})
    add_log(f"guest: {prompt[:54]}", "info")

    reply = chat_with_agent(st.session_state.messages)

    # The model degrades gracefully on a tool 500, so the raw error rarely
    # appears -- detect the graceful "queued / PMS offline" language instead.
    low = reply.lower()
    degraded = ("500 internal server error" in low or "pms database offline" in low
                or any(k in low for k in ("queued", "offline", "temporar", "technical difficult")))
    if reply.startswith("Gateway connection failed"):
        add_log("gateway unreachable — rerouting to human agent", "danger")
    elif degraded:
        add_log("PMS disruption inferred from reply text — guest got a graceful queued reply", "chaos")
    else:
        add_log("gateway replied — no tool execution confirmed", "ok")

    st.session_state.messages.append({"role": "assistant", "content": reply})
    st.rerun()


if __name__ == "__main__":
    main()
