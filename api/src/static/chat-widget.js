
(function () {
  "use strict";
  if (window.__crmChatLoaded) return;
  window.__crmChatLoaded = true;

  var self =
    document.currentScript ||
    (function () {
      var s = document.querySelectorAll('script[data-crm-chat-key]');
      return s[s.length - 1];
    })();
  if (!self) return;
  var KEY = self.getAttribute("data-crm-chat-key");
  if (!KEY) return;

  var src = self.src || "";
  var base = src.replace(/\/public\/chat\/widget\.js.*$/, "");
  if (base === src) base = "https://example.com/api/v1";

  var SESSION =
    "wc_" + Math.random().toString(36).slice(2) + Date.now().toString(36);

  function api(path) {
    return base + "/public/chat" + path;
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  fetch(api("/config?key=" + encodeURIComponent(KEY)))
    .then(function (r) { return r.json(); })
    .then(function (cfg) {
      if (cfg && cfg.enabled) render(cfg);
    })
    .catch(function () {});

  function render(cfg) {
    var accent = /^#[0-9a-f]{6}$/i.test(cfg.accent_color) ? cfg.accent_color : "#475569";
    var biz = cfg.business_name || "Chat with us";
    var greeting = cfg.greeting || "How can we help?";
    var requirePhone = cfg.require_phone !== false;

    var host = document.createElement("div");
    host.id = "crm-chat-widget";
    host.style.cssText = "position:fixed;z-index:2147483000;bottom:0;right:0;";
    document.body.appendChild(host);
    var root = host.attachShadow ? host.attachShadow({ mode: "open" }) : host;

    var css =
      ":host{all:initial}" +
      "*{box-sizing:border-box;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif}" +
      ".bubble{position:fixed;bottom:20px;right:20px;width:60px;height:60px;border-radius:50%;background:" + accent + ";box-shadow:0 6px 20px rgba(0,0,0,.22);cursor:pointer;display:flex;align-items:center;justify-content:center;transition:transform .15s ease}" +
      ".bubble:hover{transform:scale(1.06)}" +
      ".bubble svg{width:28px;height:28px;fill:#fff}" +
      ".panel{position:fixed;bottom:92px;right:20px;width:360px;max-width:calc(100vw - 32px);background:#fff;border-radius:16px;box-shadow:0 12px 40px rgba(0,0,0,.28);overflow:hidden;display:none;flex-direction:column;max-height:calc(100vh - 120px)}" +
      ".panel.open{display:flex;animation:crmpop .18s ease}" +
      "@keyframes crmpop{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}" +
      ".hd{background:" + accent + ";color:#fff;padding:18px 18px 16px}" +
      ".hd h3{margin:0;font-size:17px;font-weight:600}" +
      ".hd p{margin:4px 0 0;font-size:12.5px;opacity:.9}" +
      ".bd{padding:16px;overflow-y:auto}" +
      ".greet{background:#f1f5f9;color:#0f172a;padding:11px 13px;border-radius:12px;font-size:13.5px;line-height:1.45;margin-bottom:14px}" +
      ".f{display:block;width:100%;margin:0 0 10px;padding:11px 12px;border:1px solid #d8dee9;border-radius:9px;font-size:14px;color:#0f172a;outline:none}" +
      ".f:focus{border-color:" + accent + ";box-shadow:0 0 0 3px " + accent + "22}" +
      "textarea.f{resize:vertical;min-height:70px}" +
      ".send{width:100%;border:0;border-radius:9px;background:" + accent + ";color:#fff;font-size:15px;font-weight:600;padding:12px;cursor:pointer;transition:filter .15s}" +
      ".send:hover{filter:brightness(.94)}" +
      ".send:disabled{opacity:.6;cursor:default}" +
      ".fine{margin:10px 2px 0;font-size:10.5px;color:#94a3b8;text-align:center;line-height:1.4}" +
      ".done{padding:30px 22px;text-align:center}" +
      ".done .ok{width:52px;height:52px;border-radius:50%;background:" + accent + "1a;display:flex;align-items:center;justify-content:center;margin:0 auto 14px}" +
      ".done .ok svg{width:28px;height:28px;fill:" + accent + "}" +
      ".done h4{margin:0 0 6px;font-size:16px;color:#0f172a}" +
      ".done p{margin:0;font-size:13.5px;color:#64748b;line-height:1.5}" +
      ".err{color:#b91c1c;font-size:12.5px;margin:0 0 10px;display:none}" +
      ".brand{padding:9px;text-align:center;font-size:10.5px;color:#b4bdca;border-top:1px solid #f1f5f9}";

    var chatIcon =
      '<svg viewBox="0 0 24 24"><path d="M12 2C6.48 2 2 5.94 2 10.8c0 2.5 1.2 4.74 3.13 6.32-.13 1.2-.6 2.5-1.5 3.6-.2.24-.04.6.27.56 1.9-.27 3.4-1 4.4-1.74.97.28 2 .46 3.1.46 5.52 0 10-3.94 10-8.8C24 5.94 17.52 2 12 2z"/></svg>';
    var closeIcon =
      '<svg viewBox="0 0 24 24"><path d="M18.3 5.7a1 1 0 00-1.4 0L12 10.6 7.1 5.7A1 1 0 105.7 7.1L10.6 12l-4.9 4.9a1 1 0 101.4 1.4L12 13.4l4.9 4.9a1 1 0 001.4-1.4L13.4 12l4.9-4.9a1 1 0 000-1.4z"/></svg>';
    var checkIcon =
      '<svg viewBox="0 0 24 24"><path d="M9 16.2l-3.5-3.5a1 1 0 10-1.4 1.4l4.2 4.2a1 1 0 001.4 0l9.2-9.2a1 1 0 10-1.4-1.4L9 16.2z"/></svg>';

    var wrap = document.createElement("div");
    wrap.innerHTML =
      "<style>" + css + "</style>" +
      '<div class="bubble" part="bubble" aria-label="Open chat">' + chatIcon + "</div>" +
      '<div class="panel" role="dialog" aria-label="Chat">' +
        '<div class="hd"><h3>' + esc(biz) + "</h3><p>Send a message</p></div>" +
        '<div class="bd">' +
          '<div class="greet">' + esc(greeting) + "</div>" +
          '<form class="form">' +
            '<div class="err"></div>' +
            '<input class="f" name="name" placeholder="Your name" autocomplete="name" />' +
            '<input class="f" name="phone" placeholder="Phone number' + (requirePhone ? "" : " (optional)") + '" autocomplete="tel" inputmode="tel" />' +
            '<input class="f" name="email" placeholder="Email (optional)" autocomplete="email" inputmode="email" />' +
            '<textarea class="f" name="message" placeholder="How can we help?"></textarea>' +
            '<label><input type="checkbox" name="sms_consent" /> ' + esc(cfg.sms_consent_text) + '</label>' +
            '<button class="send" type="submit">Send</button>' +
            '<p class="fine">Your contact details will be used to respond to this message.</p>' +
          "</form>" +
        "</div>" +
        '<div class="brand"></div>' +
      "</div>";
    root.appendChild(wrap);

    var bubble = wrap.querySelector(".bubble");
    var panel = wrap.querySelector(".panel");
    var form = wrap.querySelector(".form");
    var errBox = wrap.querySelector(".err");
    var bd = wrap.querySelector(".bd");

    function toggle() {
      var open = panel.classList.toggle("open");
      bubble.innerHTML = open ? closeIcon : chatIcon;
    }
    bubble.addEventListener("click", toggle);

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      errBox.style.display = "none";
      var data = {
        key: KEY,
        sms_consent: form.elements.sms_consent.checked,
        sms_consent_text: cfg.sms_consent_text,
        name: form.elements.namedItem("name").value.trim(),
        phone: form.elements.namedItem("phone").value.trim(),
        email: form.elements.namedItem("email").value.trim(),
        message: form.elements.namedItem("message").value.trim(),
        page_url: location.href.slice(0, 500),
        session_id: SESSION,
      };
      if (data.phone && !data.sms_consent) return fail("Please confirm consent for text replies.");
      if (!data.message) return fail("Please enter a message.");
      if (!data.phone && !data.email) return fail("Please enter a phone or email.");
      if (requirePhone && !data.phone) return fail("Please enter a phone number.");

      var btn = form.querySelector(".send");
      btn.disabled = true;
      btn.textContent = "Sending…";
      fetch(api("/message"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
        .then(function (res) {
          if (!res.ok || !res.j || !res.j.ok) throw new Error((res.j && res.j.error) || "failed");
          var reply = (res.j && res.j.reply) || "Your message was received.";
          bd.innerHTML =
            '<div class="done"><div class="ok">' + checkIcon + "</div>" +
            "<h4>Message sent!</h4><p>" + esc(reply) + "</p></div>";
        })
        .catch(function () {
          btn.disabled = false;
          btn.textContent = "Send";
          fail("Something went wrong. Please try again.");
        });
    });

    function fail(m) {
      errBox.textContent = m;
      errBox.style.display = "block";
    }
  }
})();
