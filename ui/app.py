import hmac
import html
import os
import re

import streamlit as st

from repo_mentor.config import settings
from repo_mentor.ingestion.cloner import clean_github_url, parse_github_url
from repo_mentor.llm.ollama_client import (
    check_ollama_status,
    format_ollama_error,
    is_ollama_error,
)
from repo_mentor.service import (
    architecture,
    get_architecture,
    get_setup_facts,
    index_repo,
    learning_path,
    qa,
    quiz,
    repo_is_indexed,
    setup_guide,
)

GITHUB_REPO_URL = "https://github.com/rahulthakor123/repo_mentor"
SELF_HOST_DOCS_URL = f"{GITHUB_REPO_URL}#use-your-own-local-ollama"

MODES = [
    "💬 Ask a question",
    "🗺️ Learning path",
    "🛠️ Setup guide",
    "🏗️ Architecture map",
    "🎯 Quiz",
]

EXAMPLE_REPOS = [
    (
        "iammikek/fastAPI-101",
        "FastAPI REST API",
        "Best for architecture map, routes table, and quiz.",
        "https://github.com/iammikek/fastAPI-101",
    ),
    (
        "Isrealade/flaskapp-devops-ci-cd",
        "Flask + DevOps",
        "Small 13-file Flask app with CI/CD & Docker config.",
        "https://github.com/Isrealade/flaskapp-devops-ci-cd",
    ),
    (
        "rahulthakor123/whatsApp_chat_analysis",
        "WhatsApp Analyzer",
        "Compact 4-file Python project — indexes very quickly.",
        "https://github.com/rahulthakor123/whatsApp_chat_analysis",
    ),
]

STARTER_QUESTIONS = [
    "What does this project do and how is it structured?",
    "How do I install and run this project?",
    "Which file should I read first and why?",
    "Where is the main business logic implemented?",
]

CUSTOM_CSS = """
<style>
  .block-container {
    max-width: 1080px;
    padding-top: 1.5rem;
    padding-bottom: 3rem;
  }

  [data-testid="stSidebar"] {
    border-right: 1px solid rgba(148, 163, 184, 0.14);
  }
  [data-testid="stSidebar"] .block-container {
    padding-top: 1.25rem;
  }

  /* Brand mark in sidebar */
  .rm-brand {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    margin-bottom: 0.2rem;
  }
  .rm-logo {
    width: 34px;
    height: 34px;
    border-radius: 10px;
    background: linear-gradient(135deg, #6366F1 0%, #06B6D4 100%);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.05rem;
    box-shadow: 0 6px 18px rgba(99, 102, 241, 0.35);
    flex-shrink: 0;
  }
  .rm-brand-title {
    font-size: 1.15rem;
    font-weight: 700;
    color: #F8FAFC;
    letter-spacing: -0.02em;
    line-height: 1.1;
  }
  .rm-brand-sub {
    font-size: 0.72rem;
    color: #94A3B8;
  }

  /* Status pill */
  .rm-status {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.55rem 0.75rem;
    border-radius: 10px;
    font-size: 0.82rem;
    font-weight: 600;
    margin: 0.65rem 0 0.45rem 0;
    border: 1px solid transparent;
  }
  .rm-dot {
    width: 8px;
    height: 8px;
    border-radius: 999px;
    flex-shrink: 0;
  }
  .rm-status-online {
    background: rgba(16, 185, 129, 0.12);
    border-color: rgba(16, 185, 129, 0.35);
    color: #6EE7B7;
  }
  .rm-status-online .rm-dot {
    background: #10B981;
    box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.22);
  }
  .rm-status-warn {
    background: rgba(245, 158, 11, 0.12);
    border-color: rgba(245, 158, 11, 0.35);
    color: #FCD34D;
  }
  .rm-status-warn .rm-dot {
    background: #F59E0B;
    box-shadow: 0 0 0 3px rgba(245, 158, 11, 0.22);
  }
  .rm-status-offline {
    background: rgba(244, 63, 94, 0.12);
    border-color: rgba(244, 63, 94, 0.35);
    color: #FDA4AF;
  }
  .rm-status-offline .rm-dot {
    background: #F43F5E;
    box-shadow: 0 0 0 3px rgba(244, 63, 94, 0.2);
  }

  /* Hero card on welcome screen */
  .rm-hero {
    position: relative;
    overflow: hidden;
    border-radius: 20px;
    padding: 2.1rem 2rem;
    background:
      radial-gradient(circle at 88% 18%, rgba(6, 182, 212, 0.18), transparent 45%),
      radial-gradient(circle at 12% 85%, rgba(99, 102, 241, 0.22), transparent 48%),
      linear-gradient(145deg, #111A2E 0%, #0F172A 100%);
    border: 1px solid rgba(148, 163, 184, 0.18);
    margin-bottom: 1.5rem;
  }
  .rm-eyebrow {
    display: inline-block;
    font-size: 0.72rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #818CF8;
    background: rgba(99, 102, 241, 0.14);
    border: 1px solid rgba(99, 102, 241, 0.3);
    padding: 0.24rem 0.65rem;
    border-radius: 999px;
    margin-bottom: 0.85rem;
  }
  .rm-hero h1 {
    font-size: 2.15rem;
    font-weight: 800;
    letter-spacing: -0.03em;
    line-height: 1.15;
    margin: 0 0 0.65rem 0;
    color: #F8FAFC;
  }
  .rm-hero p {
    font-size: 1rem;
    line-height: 1.55;
    color: #CBD5E1;
    max-width: 680px;
    margin: 0;
  }

  /* Feature cards grid */
  .rm-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
    gap: 0.85rem;
    margin: 0.5rem 0 1.65rem 0;
  }
  .rm-card {
    background: rgba(17, 26, 46, 0.82);
    border: 1px solid rgba(148, 163, 184, 0.14);
    border-radius: 14px;
    padding: 1rem 1.05rem;
  }
  .rm-card-icon {
    font-size: 1.25rem;
    margin-bottom: 0.45rem;
  }
  .rm-card-title {
    font-size: 0.92rem;
    font-weight: 700;
    color: #F1F5F9;
    margin-bottom: 0.25rem;
  }
  .rm-card-desc {
    font-size: 0.8rem;
    color: #94A3B8;
    line-height: 1.4;
  }

  /* Active repo header bar */
  .rm-repo-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    padding: 1rem 1.25rem;
    border-radius: 16px;
    background:
      linear-gradient(120deg, rgba(99, 102, 241, 0.13), rgba(6, 182, 212, 0.08)),
      #111A2E;
    border: 1px solid rgba(148, 163, 184, 0.18);
    margin-bottom: 1.15rem;
  }
  .rm-repo-name {
    font-size: 1.12rem;
    font-weight: 700;
    color: #F8FAFC;
    text-decoration: none !important;
    letter-spacing: -0.01em;
  }
  .rm-repo-name:hover {
    color: #A5B4FC;
  }
  .rm-repo-sub {
    font-size: 0.78rem;
    color: #94A3B8;
    margin-top: 0.15rem;
  }
  .rm-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
    align-items: center;
  }
  .rm-pill {
    font-size: 0.74rem;
    font-weight: 600;
    padding: 0.26rem 0.65rem;
    border-radius: 999px;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(148, 163, 184, 0.22);
    color: #CBD5E1;
  }
  .rm-pill-accent {
    background: rgba(99, 102, 241, 0.18);
    border-color: rgba(99, 102, 241, 0.4);
    color: #C7D2FE;
  }

  /* Section header card inside modes */
  .rm-mode-head {
    margin: 0.15rem 0 0.85rem 0;
  }
  .rm-mode-head h2 {
    font-size: 1.38rem;
    font-weight: 700;
    color: #F8FAFC;
    margin: 0 0 0.15rem 0;
    letter-spacing: -0.02em;
  }
  .rm-mode-head p {
    font-size: 0.9rem;
    color: #94A3B8;
    margin: 0;
  }

  /* Output surface */
  .rm-output-wrap [data-testid="stVerticalBlockBorderWrapper"] {
    background: rgba(17, 26, 46, 0.55);
    border-color: rgba(148, 163, 184, 0.16);
    border-radius: 16px;
  }

  /* Source chips */
  .rm-source-list {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
    margin-top: 0.2rem;
  }
  .rm-source-chip {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.76rem;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    padding: 0.28rem 0.65rem;
    border-radius: 8px;
    background: rgba(15, 23, 42, 0.85);
    border: 1px solid rgba(148, 163, 184, 0.22);
    color: #93C5FD !important;
    text-decoration: none !important;
    transition: border-color 0.15s ease, background 0.15s ease;
  }
  .rm-source-chip:hover {
    border-color: rgba(99, 102, 241, 0.65);
    background: rgba(99, 102, 241, 0.14);
  }

  /* Subtle label */
  .rm-label {
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #64748B;
    margin: 0.75rem 0 0.45rem 0;
  }

  /* Metric styling */
  [data-testid="stMetric"] {
    background: rgba(17, 26, 46, 0.75);
    border: 1px solid rgba(148, 163, 184, 0.15);
    border-radius: 14px;
    padding: 0.85rem 1rem;
  }

  /* Example cards */
  .rm-example-title {
    font-size: 0.86rem;
    font-weight: 700;
    color: #F1F5F9;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    margin-bottom: 0.15rem;
  }
  .rm-example-tag {
    font-size: 0.72rem;
    font-weight: 600;
    color: #818CF8;
    margin-bottom: 0.3rem;
  }
  .rm-example-desc {
    font-size: 0.79rem;
    color: #94A3B8;
    min-height: 2.3rem;
    margin-bottom: 0.55rem;
  }

  /* Sidebar footer */
  .rm-footer {
    font-size: 0.74rem;
    color: #64748B;
    margin-top: 0.5rem;
    line-height: 1.5;
  }
  .rm-footer a {
    color: #94A3B8;
    text-decoration: none;
  }
  .rm-footer a:hover {
    color: #C7D2FE;
  }

  /* Chat polish */
  [data-testid="stChatMessage"] {
    background: rgba(17, 26, 46, 0.5);
    border: 1px solid rgba(148, 163, 184, 0.12);
    border-radius: 14px;
    padding: 0.9rem 1.05rem;
    margin-bottom: 0.65rem;
  }
  .stButton > button[kind="primary"] {
    border-radius: 10px;
    font-weight: 600;
    background: linear-gradient(135deg, #6366F1 0%, #4F46E5 100%);
    border: none;
    box-shadow: 0 4px 14px rgba(99, 102, 241, 0.28);
  }
  .stButton > button[kind="primary"]:hover {
    background: linear-gradient(135deg, #818CF8 0%, #6366F1 100%);
  }
</style>
"""

st.set_page_config(
    page_title="Repo Mentor — Learn any GitHub repo step by step",
    page_icon="🧭",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

_pw = os.environ.get("DEMO_PASSWORD")
if _pw and not st.session_state.get("authed"):
    _, mid, _ = st.columns([1, 1.3, 1])
    with mid:
        st.markdown(
            """
            <div class="rm-hero" style="text-align:center; margin-top: 3rem;">
              <div class="rm-eyebrow">Protected Demo</div>
              <h1>🧭 Repo Mentor</h1>
              <p style="margin: 0 auto;">Enter the access password to continue.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        entered = st.text_input("Password", type="password", label_visibility="collapsed", placeholder="Enter password")
        if entered and hmac.compare_digest(entered, _pw):
            st.session_state["authed"] = True
            st.rerun()
        elif entered:
            st.error("Wrong password")
    st.stop()

_uses_ollama = (
    settings.llm_provider.lower() == "ollama"
    or settings.embedding_provider.lower() == "ollama"
)

if "messages" not in st.session_state:
    st.session_state["messages"] = []
if "feature_outputs" not in st.session_state:
    st.session_state["feature_outputs"] = {}
if "repo_url_input" not in st.session_state:
    st.session_state["repo_url_input"] = ""
if "pending_url" in st.session_state:
    st.session_state["repo_url_input"] = st.session_state.pop("pending_url")


@st.cache_data(ttl=15, show_spinner=False)
def cached_ollama_status() -> dict:
    return check_ollama_status(timeout=3.0)


@st.cache_data(show_spinner=False)
def cached_repo_meta(repo_id: str) -> dict:
    facts = get_setup_facts(repo_id)
    arch = get_architecture(repo_id)
    return {
        "language": facts.language or "unknown",
        "packages": len(facts.packages),
        "subprojects": len(facts.subprojects),
        "source_files": arch["total"],
        "arch_lang": arch.get("language", "unknown"),
        "routes": len(arch["routes"]),
    }


def render_ai_status():
    if not _uses_ollama:
        st.markdown(
            f'<div class="rm-status rm-status-online"><span class="rm-dot"></span>LLM: {html.escape(settings.llm_provider)}</div>',
            unsafe_allow_html=True,
        )
        return

    status = cached_ollama_status()
    if status["online"] and not status["missing_models"]:
        st.markdown(
            '<div class="rm-status rm-status-online"><span class="rm-dot"></span>AI Online · Ollama connected</div>',
            unsafe_allow_html=True,
        )
    elif status["online"]:
        missing = html.escape(", ".join(status["missing_models"]))
        st.markdown(
            f'<div class="rm-status rm-status-warn"><span class="rm-dot"></span>Missing model: {missing}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="rm-status rm-status-offline"><span class="rm-dot"></span>AI Offline · Host paused</div>',
            unsafe_allow_html=True,
        )
        st.caption(
            "Ask the host to start Ollama, or "
            f"[run it with your own Ollama]({SELF_HOST_DOCS_URL}). "
            "Indexed repos can still use the Quiz."
        )

    if st.button("↻ Refresh status", use_container_width=True):
        cached_ollama_status.clear()
        st.rerun()


def run_index(raw_url: str):
    try:
        clean_url = clean_github_url(raw_url)
        already_indexed = repo_is_indexed(clean_url)
    except ValueError as e:
        st.sidebar.error(str(e))
        return

    if not already_indexed and settings.embedding_provider.lower() == "ollama":
        fresh = check_ollama_status(timeout=3.0)
        cached_ollama_status.clear()
        if not fresh["online"]:
            st.sidebar.error(
                f"Cannot index a new repo right now: {fresh['error']}\n\n"
                "Start Ollama and the tunnel on the host machine, then try again."
            )
            return
        if settings.ollama_embedding_model in fresh["missing_models"]:
            st.sidebar.error(
                f"Missing embedding model `{settings.ollama_embedding_model}`. "
                f"Run `ollama pull {settings.ollama_embedding_model}` on the host."
            )
            return

    bar = st.progress(0, text="Cloning and reading repository files...")
    try:
        repo_id = index_repo(
            clean_url,
            lambda done, total: bar.progress(
                done / total, text=f"Embedding code chunks ({done}/{total})..."
            ),
        )
    except Exception as e:
        bar.empty()
        if is_ollama_error(e):
            cached_ollama_status.clear()
            st.sidebar.error(format_ollama_error(e))
        else:
            st.sidebar.error(
                f"Could not index this repo: {e}\n\n"
                "Check that the URL is a public GitHub repo and that Ollama is running."
            )
        return

    st.session_state.update(
        repo_id=repo_id,
        url=clean_url,
        messages=[],
        feature_outputs={},
        quiz=None,
    )
    cached_repo_meta.clear()
    bar.empty()
    st.toast(f"Ready: {repo_id.replace('__', '/')}", icon="✅")
    st.rerun()


MERMAID = re.compile(r"```mermaid\n(.*?)\n```", re.S)


def render_mermaid(code: str):
    page = f"""
<!DOCTYPE html>
<html>
<head>
<style>
  body {{
    margin: 0;
    padding: 16px;
    background: #0F172A;
    color: #E2E8F0;
    font-family: ui-sans-serif, system-ui, -apple-system, sans-serif;
    display: flex;
    justify-content: center;
  }}
  .mermaid svg {{
    max-width: 100%;
    height: auto;
  }}
</style>
</head>
<body>
  <div class="mermaid">{html.escape(code)}</div>
  <script type="module">
    import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";
    mermaid.initialize({{
      startOnLoad: true,
      theme: "base",
      themeVariables: {{
        darkMode: true,
        background: "#0F172A",
        primaryColor: "#1E293B",
        primaryTextColor: "#F1F5F9",
        primaryBorderColor: "#6366F1",
        lineColor: "#818CF8",
        secondaryColor: "#111A2E",
        tertiaryColor: "#0F172A",
        fontFamily: "ui-sans-serif, system-ui, sans-serif"
      }}
    }});
  </script>
</body>
</html>"""
    with st.container(border=True):
        st.iframe(page, height=500)
    with st.expander("View Mermaid source"):
        st.code(code, language="mermaid")


def render_message(text: str):
    pos = 0
    for m in MERMAID.finditer(text):
        if text[pos : m.start()].strip():
            st.markdown(text[pos : m.start()])
        render_mermaid(m.group(1))
        pos = m.end()
    if text[pos:].strip():
        st.markdown(text[pos:])


def show_sources(sources):
    seen = set()
    chips = []
    for s in sources:
        key = (s["file_path"], s["start_line"])
        if key in seen:
            continue
        seen.add(key)
        link = f"{st.session_state.url}/blob/HEAD/{s['file_path']}#L{s['start_line']}-L{s['end_line']}"
        label = f"{s['file_path']}:{s['start_line']}-{s['end_line']}"
        chips.append(
            f'<a class="rm-source-chip" href="{html.escape(link, quote=True)}" '
            f'target="_blank" rel="noopener noreferrer">📄 {html.escape(label)}</a>'
        )
    if chips:
        with st.expander(f"📂 Sources ({len(chips)} referenced chunks)"):
            st.markdown(
                f'<div class="rm-source-list">{"".join(chips)}</div>',
                unsafe_allow_html=True,
            )


def render_welcome():
    st.markdown(
        """
        <div class="rm-hero">
          <div class="rm-eyebrow">AI Codebase Tutor · Powered by Ollama</div>
          <h1>Understand any GitHub repo<br/>step by step.</h1>
          <p>
            Paste a public repository URL to get grounded answers with exact file and line citations,
            a guided reading order, setup commands, an architecture diagram, and a quiz built straight from real code.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div class="rm-grid">
          <div class="rm-card">
            <div class="rm-card-icon">💬</div>
            <div class="rm-card-title">Q&amp;A with Sources</div>
            <div class="rm-card-desc">Ask how anything works and jump directly to the cited lines on GitHub.</div>
          </div>
          <div class="rm-card">
            <div class="rm-card-icon">🗺️</div>
            <div class="rm-card-title">Learning Path</div>
            <div class="rm-card-desc">A computed reading order from entry point to core modules, plus a first exercise.</div>
          </div>
          <div class="rm-card">
            <div class="rm-card-icon">🛠️</div>
            <div class="rm-card-title">Setup Guide</div>
            <div class="rm-card-desc">Exact install commands, environment variables, and library explanations.</div>
          </div>
          <div class="rm-card">
            <div class="rm-card-icon">🏗️</div>
            <div class="rm-card-title">Architecture Map</div>
            <div class="rm-card-desc">Interactive import graph, detected API routes, and a summary of every key file.</div>
          </div>
          <div class="rm-card">
            <div class="rm-card-icon">🎯</div>
            <div class="rm-card-title">Verified Quiz</div>
            <div class="rm-card-desc">Multiple-choice questions generated from real code — zero hallucinations.</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div class="rm-label">Try an example repository</div>', unsafe_allow_html=True)
    cols = st.columns(len(EXAMPLE_REPOS), gap="medium")
    for col, (label, tag, desc, ex_url) in zip(cols, EXAMPLE_REPOS):
        with col:
            with st.container(border=True):
                st.markdown(
                    f'<div class="rm-example-title">{html.escape(label)}</div>'
                    f'<div class="rm-example-tag">{html.escape(tag)}</div>'
                    f'<div class="rm-example-desc">{html.escape(desc)}</div>',
                    unsafe_allow_html=True,
                )
                if st.button("Explore repo →", key=f"ex-{label}", use_container_width=True):
                    st.session_state["pending_url"] = ex_url
                    st.session_state["auto_index_url"] = ex_url
                    st.rerun()


def render_repo_header(repo_id: str, clean_url: str, level: str):
    try:
        owner, name, _ = parse_github_url(clean_url)
        display_name = f"{owner}/{name}"
    except ValueError:
        display_name = repo_id.replace("__", "/")

    meta = cached_repo_meta(repo_id)
    lang_map = {"python": "Python", "node": "Node.js", "multi": "Multi-project"}
    lang = lang_map.get(meta["language"], "Code")
    pills = [
        f'<span class="rm-pill rm-pill-accent">{html.escape(level.capitalize())} mode</span>',
        f'<span class="rm-pill">{html.escape(lang)}</span>',
    ]
    if meta["subprojects"] > 0:
        pills.append(f'<span class="rm-pill">{meta["subprojects"]} subprojects</span>')
    if meta["source_files"] > 0:
        sf_label = "JS/TS files" if meta["arch_lang"] == "javascript" else "Python files"
        pills.append(f'<span class="rm-pill">{meta["source_files"]} {sf_label}</span>')
    if meta["routes"] > 0:
        pills.append(f'<span class="rm-pill">{meta["routes"]} routes</span>')
    if meta["packages"] > 0:
        pills.append(f'<span class="rm-pill">{meta["packages"]} packages</span>')

    st.markdown(
        f"""
        <div class="rm-repo-bar">
          <div>
            <a class="rm-repo-name" href="{html.escape(clean_url, quote=True)}" target="_blank" rel="noopener noreferrer">
              📦 {html.escape(display_name)} ↗
            </a>
            <div class="rm-repo-sub">Indexed &amp; ready — switch modes from the sidebar</div>
          </div>
          <div class="rm-pills">{"".join(pills)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def handle_question(question_text: str, level: str):
    st.session_state["messages"].append({"role": "user", "content": question_text})
    with st.chat_message("user"):
        st.markdown(question_text)
    try:
        stream, sources = qa.run_stream(st.session_state["repo_id"], question_text, level)
        with st.chat_message("assistant"):
            answer = st.write_stream(stream)
            if sources:
                show_sources(sources)
        st.session_state["messages"].append(
            {"role": "assistant", "content": answer, "sources": sources}
        )
    except Exception as e:
        if is_ollama_error(e):
            cached_ollama_status.clear()
            st.error(format_ollama_error(e))
        else:
            st.error(f"Something went wrong: {e}")


def render_generated_feature(
    key: str,
    title: str,
    subtitle: str,
    button_label: str,
    run_stream,
    arg: str,
    level: str,
    is_diagram: bool = False,
):
    st.markdown(
        f'<div class="rm-mode-head"><h2>{html.escape(title)}</h2><p>{html.escape(subtitle)}</p></div>',
        unsafe_allow_html=True,
    )
    saved = st.session_state["feature_outputs"].get(key)
    c1, c2, _ = st.columns([1.4, 1.1, 2.5])
    with c1:
        gen = st.button(
            "↻ Regenerate" if saved else button_label,
            type="primary",
            use_container_width=True,
        )
    with c2:
        if saved:
            st.download_button(
                "↓ Download .md",
                data=saved["content"],
                file_name=f"{st.session_state['repo_id']}-{key}.md",
                mime="text/markdown",
                use_container_width=True,
            )

    if gen:
        try:
            if is_diagram:
                with st.spinner("Analyzing imports, endpoints, and file roles..."):
                    stream, _ = run_stream(st.session_state["repo_id"], arg, level)
                    content = "".join(stream)
            else:
                with st.container(border=True):
                    stream, _ = run_stream(st.session_state["repo_id"], arg, level)
                    content = st.write_stream(stream)
            st.session_state["feature_outputs"][key] = {"content": content, "level": level}
            st.rerun()
        except Exception as e:
            if is_ollama_error(e):
                cached_ollama_status.clear()
                st.error(format_ollama_error(e))
            else:
                st.error(f"Something went wrong: {e}")
            return

    if saved:
        if saved["level"] != level:
            st.caption(
                f"Currently showing **{saved['level']}** version — click **Regenerate** for **{level}**."
            )
        if is_diagram:
            render_message(saved["content"])
        else:
            with st.container(border=True):
                render_message(saved["content"])
    else:
        with st.container(border=True):
            st.caption(f"Click **{button_label}** above to build it from this repo's code.")


# ---------------- SIDEBAR ----------------
with st.sidebar:
    st.markdown(
        """
        <div class="rm-brand">
          <div class="rm-logo">🧭</div>
          <div>
            <div class="rm-brand-title">Repo Mentor</div>
            <div class="rm-brand-sub">GitHub Codebase Tutor</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    render_ai_status()
    st.divider()

    st.markdown('<div class="rm-label">Repository</div>', unsafe_allow_html=True)
    url = st.text_input(
        "GitHub repo URL",
        key="repo_url_input",
        placeholder="https://github.com/owner/repo",
        label_visibility="collapsed",
    )
    level = st.segmented_control(
        "Explain level",
        options=["beginner", "advanced"],
        default="beginner",
        format_func=str.capitalize,
        label_visibility="collapsed",
    ) or "beginner"

    clicked_index = st.button("⚡ Index repo", type="primary", use_container_width=True)

    st.divider()
    st.markdown('<div class="rm-label">Workspace</div>', unsafe_allow_html=True)
    mode = st.radio("Mode", MODES, label_visibility="collapsed")

    if "repo_id" in st.session_state and st.session_state["messages"]:
        if st.button("🗑️ Clear chat", use_container_width=True):
            st.session_state["messages"] = []
            st.rerun()

    st.divider()
    st.markdown(
        f'<div class="rm-footer">'
        f'Model: <code>{html.escape(settings.ollama_llm_model)}</code> · '
        f'<a href="{GITHUB_REPO_URL}" target="_blank" rel="noopener noreferrer">GitHub ↗</a><br/>'
        f'<a href="{SELF_HOST_DOCS_URL}" target="_blank" rel="noopener noreferrer">Run with your own Ollama ↗</a>'
        f'</div>',
        unsafe_allow_html=True,
    )

# Trigger indexing either from sidebar button or example card click
auto_url = st.session_state.pop("auto_index_url", None)
if auto_url:
    run_index(auto_url)
elif clicked_index:
    if url.strip():
        run_index(url)
    else:
        st.sidebar.warning("Paste a GitHub repo URL first.")

# ---------------- MAIN AREA ----------------
if "repo_id" not in st.session_state:
    render_welcome()
    st.stop()

render_repo_header(st.session_state["repo_id"], st.session_state["url"], level)

if mode == MODES[0]:
    st.markdown(
        '<div class="rm-mode-head"><h2>Ask a question</h2>'
        '<p>Answers are grounded strictly in retrieved code chunks with clickable GitHub line links.</p></div>',
        unsafe_allow_html=True,
    )

    queued_q = st.session_state.pop("queued_question", None)
    if not st.session_state["messages"] and not queued_q:
        st.markdown('<div class="rm-label">Suggested questions</div>', unsafe_allow_html=True)
        qcols = st.columns(2)
        for i, qtext in enumerate(STARTER_QUESTIONS):
            with qcols[i % 2]:
                if st.button(qtext, key=f"starter-{i}", use_container_width=True):
                    st.session_state["queued_question"] = qtext
                    st.rerun()

    for m in st.session_state["messages"]:
        with st.chat_message(m["role"]):
            render_message(m["content"])
            if m.get("sources"):
                show_sources(m["sources"])

    typed = st.chat_input("Ask about the repo... (e.g. How does authentication work?)")
    prompt = queued_q or typed
    if prompt:
        handle_question(prompt, level)

elif mode == MODES[1]:
    render_generated_feature(
        key="learning_path",
        title="🗺️ Learning path",
        subtitle="A step-by-step reading order computed from imports and entry points, plus a starter exercise.",
        button_label="Generate learning path",
        run_stream=learning_path.run_stream,
        arg="",
        level=level,
    )

elif mode == MODES[2]:
    render_generated_feature(
        key="setup_guide",
        title="🛠️ Setup guide",
        subtitle="Exact install commands, environment variables, run steps, and library notes for Windows.",
        button_label="Generate setup guide",
        run_stream=setup_guide.run_stream,
        arg=st.session_state["url"],
        level=level,
    )

elif mode == MODES[3]:
    render_generated_feature(
        key="architecture_map",
        title="🏗️ Architecture map",
        subtitle="Import dependency diagram, detected API endpoints, and a one-line role for each key file.",
        button_label="Generate architecture map",
        run_stream=architecture.run_stream,
        arg="",
        level=level,
        is_diagram=True,
    )

elif mode == MODES[4]:
    st.markdown(
        '<div class="rm-mode-head"><h2>🎯 Code Quiz</h2>'
        '<p>Multiple-choice questions generated directly from the real repository structure — answers are code-verified.</p></div>',
        unsafe_allow_html=True,
    )
    qs = st.session_state.get("quiz")
    c1, _ = st.columns([1.3, 3.7])
    with c1:
        new_quiz = st.button("↻ New quiz", type="primary", use_container_width=True)

    if new_quiz or qs is None or qs["repo"] != st.session_state["repo_id"]:
        rnd = (qs["round"] + 1) if qs else 1
        qs = {
            "repo": st.session_state["repo_id"],
            "round": rnd,
            "checked": False,
            "questions": quiz.generate(
                st.session_state["repo_id"], f"{st.session_state['repo_id']}-{rnd}"
            ),
        }
        st.session_state["quiz"] = qs

    if not qs["questions"]:
        st.warning("This repo doesn't have enough source files (at least 4) to build a quiz.")
    else:
        picked = []
        for i, q in enumerate(qs["questions"], 1):
            with st.container(border=True):
                choice = st.radio(
                    f"**Q{i}.** {q['q']}",
                    q["options"],
                    index=None,
                    key=f"quiz-{qs['repo']}-{qs['round']}-{i}",
                )
                picked.append(choice)
                if qs["checked"]:
                    if choice == q["answer"]:
                        st.success(f"Correct — {q['why']}")
                    else:
                        label = "No answer selected" if choice is None else "Not quite"
                        st.error(f"{label} — {q['why']}")

        check_col, _ = st.columns([1.3, 3.7])
        with check_col:
            if st.button("✅ Check answers", type="primary", use_container_width=True):
                qs["checked"] = True
                st.rerun()

        if qs["checked"]:
            total = len(qs["questions"])
            score = sum(1 for q, a in zip(qs["questions"], picked) if a == q["answer"])
            pct = round((score / total) * 100)
            m1, m2, m3 = st.columns(3)
            m1.metric("Score", f"{score} / {total}")
            m2.metric("Accuracy", f"{pct}%")
            m3.metric("Result", "Great job!" if pct >= 80 else ("Keep going" if pct >= 40 else "Try again"))
