from dashboard.agenti_ia import da_intestazioni

CHROME = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
SAFARI = "Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"


def test_browser_normali_passano():
    assert not da_intestazioni({"User-Agent": CHROME})
    assert not da_intestazioni({"User-Agent": SAFARI})
    assert not da_intestazioni({})


def test_programmi_di_ia_e_automatici_bloccati():
    for ua in ("Mozilla/5.0 (compatible; GPTBot/1.2; +https://openai.com/gptbot)",
               "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ChatGPT-User/1.0)",
               "Mozilla/5.0 (compatible; Claude-User/1.0; +Claude-User@anthropic.com)",
               "Mozilla/5.0 (compatible; Perplexity-User/1.0)",
               CHROME.replace("Chrome/", "HeadlessChrome/"),
               "python-requests/2.32.3"):
        assert da_intestazioni({"User-Agent": ua}), ua


def test_richieste_firmate_dagli_agenti_bloccate():
    assert da_intestazioni({"User-Agent": CHROME, "Signature-Agent": '"https://chatgpt.com"'})
