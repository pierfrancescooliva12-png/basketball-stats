/* Testi dei componenti in inglese (lavagna, lavagna sul video, tocchi).
   Le pagine dei componenti sono scritte in italiano: quando Streamlit passa «traduzioni»
   (testo italiano -> inglese, i numeri come {n}), i testi visibili e gli attributi che si
   leggono si sostituiscono, anche quelli che il componente aggiunge dopo. */
(function () {
  var MAPPA = null, ATTR = ["title", "placeholder", "aria-label", "alt"];
  var NUM = /[-+−]?\d+(?:[.,]\d+)?/g;
  function traduci(s) {
    if (!MAPPA || !s) return null;
    var grezzo = s.trim();
    if (!grezzo) return null;
    var k = grezzo.replace(/\s+/g, " ");
    var v = MAPPA[k];
    if (v == null) {
      var nums = k.match(NUM);
      if (!nums) return null;
      var m = MAPPA[k.replace(NUM, "{n}")];
      if (m == null) return null;
      var i = 0;
      v = m.replace(/\{n\}/g, function () { return (nums[i++] || "").replace(",", "."); });
    }
    return s.replace(grezzo, v);
  }
  function giro(radice) {
    if (!MAPPA || !radice) return;
    var w = document.createTreeWalker(radice, NodeFilter.SHOW_TEXT, {acceptNode: function (n) {
      var p = n.parentNode && n.parentNode.nodeName;
      return p === "SCRIPT" || p === "STYLE" ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
    }});
    var n;
    while ((n = w.nextNode())) {
      var t = traduci(n.nodeValue);
      if (t != null && t !== n.nodeValue) n.nodeValue = t;
    }
    var els = radice.querySelectorAll ? radice.querySelectorAll("[title],[placeholder],[aria-label],[alt]") : [];
    for (var i = 0; i < els.length; i++) {
      for (var j = 0; j < ATTR.length; j++) {
        var a = els[i].getAttribute(ATTR[j]);
        var t2 = a && traduci(a);
        if (t2 != null && t2 !== a) els[i].setAttribute(ATTR[j], t2);
      }
    }
  }
  var inAttesa = false;
  function pianifica() {
    if (inAttesa) return;
    inAttesa = true;
    requestAnimationFrame(function () { inAttesa = false; giro(document.body); });
  }
  window.assistTraduci = function (s) { return traduci(s) || s; };
  window.addEventListener("message", function (ev) {
    var d = ev.data || {};
    if (d.type !== "streamlit:render" || MAPPA) return;
    var t = (d.args || {}).traduzioni;
    if (!t || typeof t !== "object") return;
    MAPPA = t;
    document.documentElement.lang = "en";
    giro(document.body);
    new MutationObserver(pianifica).observe(document.body, {subtree: true, childList: true,
      characterData: true, attributes: true, attributeFilter: ATTR});
  });
})();
