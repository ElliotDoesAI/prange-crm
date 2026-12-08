
(function () {
  "use strict";

  var APP_BASE = "__APP_BASE_URL__";

  var self =
    document.currentScript ||
    (function () {
      var s = document.querySelectorAll("script[data-crm-form]");
      return s[s.length - 1];
    })();
  if (!self) return;

  var slug = self.getAttribute("data-crm-form");
  if (!slug) return;
  var height = parseInt(self.getAttribute("data-height"), 10) || 700;

  var qs = [];
  try {
    var params = new URLSearchParams(window.location.search);
    params.forEach(function (v, k) {
      if (/^utm_|^(gclid|fbclid)$/.test(k)) qs.push(k + "=" + encodeURIComponent(v));
    });
  } catch (e) {
    
  }
  qs.push("ref=" + encodeURIComponent((location.origin + location.pathname).slice(0, 500)));

  var src =
    APP_BASE + "/forms/" + encodeURIComponent(slug) + "?embed=1&" + qs.join("&");

  var iframe = document.createElement("iframe");
  iframe.src = src;
  iframe.title = "Form";
  iframe.style.cssText =
    "width:100%;border:0;display:block;height:" + height + "px;";
  iframe.setAttribute("scrolling", "no");

  self.parentNode.insertBefore(iframe, self.nextSibling);

  window.addEventListener("message", function (event) {
    if (event.source !== iframe.contentWindow || event.origin !== new URL(iframe.src).origin) return;
    var data = event.data;
    if (!data || typeof data !== "object") return;
    if (data.type === "crm-form:resize" && data.height) {
      iframe.style.height = String(data.height) + "px";
    } else if (data.type === "crm-form:redirect" && data.url) {
      try {
        var target = new URL(data.url, iframe.src);
        if (target.protocol === "https:" || (target.protocol === "http:" && target.origin === location.origin)) {
          location.assign(target.href);
        }
      } catch (e) {
        return;
      }
    }
  });
})();
