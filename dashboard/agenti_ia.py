"""Niente accesso alla piattaforma per i programmi di intelligenza artificiale e i browser automatici.

Due controlli, a ogni apertura della pagina (prima e dopo l'accesso):
- sul server, l'intestazione della richiesta: i programmi che si dichiarano (GPTBot, ClaudeBot,
  ChatGPT-User, Perplexity-User…), quelli che firmano le richieste (Signature-Agent) e i browser
  senza schermo usati dagli agenti (HeadlessChrome);
- nel browser, navigator.webdriver: vero quando il browser è guidato da un programma (Playwright,
  Selenium, Puppeteer): la pagina viene sostituita dall'avviso.

Non può riconoscere chi copia a mano testi, schermate o PDF in un assistente: per quello valgono le
condizioni d'uso, ricordate nella pagina di accesso."""

import streamlit as st

# parti del nome con cui si presentano i programmi di intelligenza artificiale e di raccolta dati
AGENTI = (
    "gptbot", "chatgpt-user", "chatgpt agent", "oai-searchbot", "openai",
    "claudebot", "claude-user", "claude-searchbot", "claude-web", "anthropic-ai", "anthropic",
    "perplexitybot", "perplexity-user", "perplexity",
    "ccbot", "bytespider", "meta-externalagent", "meta-externalfetcher", "amazonbot",
    "google-extended", "googleother", "google-cloudvertexbot", "gemini",
    "applebot-extended", "cohere-ai", "cohere-training-data-crawler", "mistralai-user",
    "diffbot", "youbot", "duckassistbot", "ai2bot", "timpibot", "imagesiftbot", "omgili",
    "petalbot", "pangubot", "kangaroo bot", "firecrawl", "scrapy", "webzio",
    "headlesschrome", "phantomjs", "puppeteer", "playwright", "selenium",
    "python-requests", "python-httpx", "aiohttp", "go-http-client", "node-fetch", "axios",
)

# in due lingue: qui la lingua di chi apre la pagina non è ancora nota
AVVISO = ("Accesso non consentito a programmi di intelligenza artificiale e browser automatici: la "
          "piattaforma si usa solo da un browser normale, con le proprie credenziali.<br><br>"
          "Access by AI tools and automated browsers is not allowed: the platform can only be used from "
          "a regular browser, with your own credentials.")


def da_intestazioni(intestazioni) -> bool:
    """Vero se la richiesta viene da un programma di intelligenza artificiale o automatico."""
    try:
        ua = (intestazioni.get("User-Agent") or "").lower()
        firma = intestazioni.get("Signature-Agent") or intestazioni.get("Signature-Input")
    except Exception:  # noqa: BLE001
        return False
    return bool(firma) or any(a in ua for a in AGENTI)


JS = """
<script>
(function () {
  try {
    if (!navigator.webdriver) return;
    var d = window.parent.document;
    d.title = "ASSIST";
    d.body.innerHTML = '<div style="max-width:560px;margin:15vh auto;padding:0 16px;'
      + 'font:500 18px/1.5 system-ui,sans-serif;color:#141413">' + %s + '</div>';
  } catch (e) {}
})();
</script>
"""

CSS = """<style>.st-key-controllo_agenti {display: none;}</style>"""


def blocca() -> None:
    """Ferma la pagina per i programmi riconosciuti dal server; per gli altri aggiunge il controllo
    nel browser."""
    avviso = AVVISO
    try:
        intestazioni = st.context.headers
    except Exception:  # noqa: BLE001
        intestazioni = {}
    if da_intestazioni(intestazioni):
        st.markdown(f'<div class="accesso-bloccato" style="max-width:560px;margin:15vh auto;'
                    f'font-size:18px">{avviso}</div>', unsafe_allow_html=True)
        st.stop()
    import json
    st.markdown(CSS, unsafe_allow_html=True)
    with st.container(key="controllo_agenti"):
        st.iframe(JS % json.dumps(avviso), height=1)
