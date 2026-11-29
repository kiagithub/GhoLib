(function () {
  "use strict";

  var POLL_INTERVAL_MS = 12000;
  var STORAGE_KEY = "homeLibraryKindleConnected";
  var LAST_POLL_KEY = "homeLibraryKindleLastPoll";
  var LAST_STATUS_KEY = "homeLibraryKindleLastStatus";
  var pollTimer = null;

  function getCsrfToken() {
    var input = document.querySelector('input[name="csrf_token"]');
    return input ? input.value : "";
  }

  function ensureToastContainer() {
    var existing = document.getElementById("kindle-usb-toast");
    if (existing) {
      return existing;
    }
    var toast = document.createElement("div");
    toast.id = "kindle-usb-toast";
    toast.setAttribute("role", "status");
    toast.style.cssText =
      "position:fixed;right:20px;bottom:20px;z-index:1060;max-width:340px;" +
      "background:rgba(22,28,36,0.96);color:#fff;border:1px solid rgba(46,204,113,0.5);" +
      "border-radius:10px;padding:12px 14px;box-shadow:0 10px 28px rgba(0,0,0,0.4);" +
      "display:none;align-items:center;gap:10px;font-size:13px;";
    document.body.appendChild(toast);
    return toast;
  }

  function showKindleToast(message, showOpenLink) {
    var toast = ensureToastContainer();
    toast.innerHTML = "";
    var dot = document.createElement("span");
    dot.style.cssText =
      "width:10px;height:10px;border-radius:50%;background:#2ecc71;flex:0 0 auto;";
    var text = document.createElement("span");
    text.style.flex = "1 1 auto";
    text.textContent = message;
    toast.appendChild(dot);
    toast.appendChild(text);

    if (showOpenLink) {
      var link = document.createElement("a");
      link.href = "/kindle/";
      link.textContent = "Open";
      link.className = "btn btn-success btn-xs";
      toast.appendChild(link);
    }

    var closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.textContent = "×";
    closeBtn.setAttribute("aria-label", "Dismiss");
    closeBtn.style.cssText =
      "background:transparent;border:none;color:#aaa;font-size:16px;cursor:pointer;padding:0 4px;";
    closeBtn.addEventListener("click", function () {
      toast.style.display = "none";
    });
    toast.appendChild(closeBtn);
    toast.style.display = "flex";
  }

  function updateUi(status) {
    var connected = Boolean(status && status.connected);
    var deviceName = (status && status.device && status.device.name) || "Kindle";

    var badge = document.getElementById("kindle-usb-nav-badge");
    if (badge) {
      if (connected) {
        badge.hidden = false;
        badge.textContent = "USB";
        badge.title = deviceName + " connected";
      } else {
        badge.hidden = true;
      }
    }

    var detailGroup = document.getElementById("kindle-usb-detail-group");
    if (detailGroup) {
      detailGroup.style.display = connected ? "" : "none";
    }

    try {
      var prev = sessionStorage.getItem(STORAGE_KEY) === "1";
      if (connected && !prev && window.location.pathname.indexOf("/kindle") !== 0) {
        showKindleToast(deviceName + " connected via USB", true);
      }
      sessionStorage.setItem(STORAGE_KEY, connected ? "1" : "0");
    } catch (_err) {
      // Ignore storage restrictions.
    }
  }

  function pollStatus(force) {
    if (document.hidden) {
      return;
    }
    var now = Date.now();
    if (!force) {
      try {
        var lastAt = parseInt(sessionStorage.getItem(LAST_POLL_KEY) || "0", 10);
        var cachedRaw = sessionStorage.getItem(LAST_STATUS_KEY);
        if (cachedRaw && now - lastAt < POLL_INTERVAL_MS) {
          updateUi(JSON.parse(cachedRaw));
          return;
        }
      } catch (_err) {
        // Ignore storage errors.
      }
    }
    fetch("/kindle/api/status", {
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    })
      .then(function (resp) {
        if (!resp.ok) {
          return null;
        }
        return resp.json();
      })
      .then(function (data) {
        if (data) {
          try {
            sessionStorage.setItem(LAST_POLL_KEY, String(Date.now()));
            sessionStorage.setItem(LAST_STATUS_KEY, JSON.stringify(data));
          } catch (_err) {
            // Ignore storage errors.
          }
          updateUi(data);
        }
      })
      .catch(function () {
        // Silently ignore transient network errors.
      });
  }

  function bindDetailSendButtons() {
    var links = document.querySelectorAll("[data-kindle-usb-send]");
    links.forEach(function (link) {
      link.addEventListener("click", function (event) {
        event.preventDefault();
        var url = link.getAttribute("data-url");
        var fmt = link.getAttribute("data-format") || "azw3";
        if (!url) {
          return;
        }
        showKindleToast("Converting & sending (" + fmt.toUpperCase() + ") to Kindle...", false);
        var body = new URLSearchParams();
        body.append("csrf_token", getCsrfToken());
        body.append("format", fmt);

        fetch(url, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            Accept: "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/x-www-form-urlencoded",
          },
          body: body.toString(),
        })
          .then(function (resp) {
            return resp.json().then(function (json) {
              return { ok: resp.ok, json: json };
            });
          })
          .then(function (res) {
            if (res.ok && res.json && res.json.ok) {
              showKindleToast(res.json.message || "Sent to Kindle.", true);
            } else {
              var msg = (res.json && res.json.error) || "Could not send to Kindle.";
              showKindleToast(msg, false);
            }
          })
          .catch(function () {
            showKindleToast("Network error while sending to Kindle.", false);
          });
      });
    });
  }

  function bindAjaxImportForms() {
    var forms = document.querySelectorAll("form[data-kindle-ajax-import]");
    forms.forEach(function (form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        if (form.getAttribute("data-in-library") === "1") {
          var titleInput = form.querySelector('input[name="title"]');
          var titleText = (titleInput && titleInput.value) || "This book";
          if (!window.confirm(titleText + " is already in your library. Re-download it anyway?")) {
            return;
          }
        }
        var btn = form.querySelector('button[type="submit"]');
        var origHtml = btn ? btn.innerHTML : "";
        if (btn) {
          btn.disabled = true;
          btn.textContent = "Downloading & fetching metadata...";
        }

        var body = new URLSearchParams(new FormData(form));
        fetch(form.action, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            Accept: "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/x-www-form-urlencoded",
          },
          body: body.toString(),
        })
          .then(function (resp) {
            return resp.json().then(function (json) {
              return { ok: resp.ok, json: json };
            });
          })
          .then(function (res) {
            if (res.ok && res.json && res.json.ok) {
              showKindleToast(res.json.message || "Imported to Home Library.", false);
              form.setAttribute("data-in-library", "1");
              if (btn) {
                btn.className = "btn btn-success btn-xs";
                btn.textContent = "Imported ✓";
                btn.disabled = false;
              }
              var row = form.closest("tr");
              var statusCell = row ? row.querySelector("[data-kindle-status-cell]") : null;
              if (statusCell && res.json.book_url) {
                statusCell.innerHTML = "";
                var link = document.createElement("a");
                link.href = res.json.book_url;
                link.className = "kindle-badge-match";
                link.textContent =
                  res.json.result && res.json.result.mode === "calibre"
                    ? "In Library"
                    : "Imported";
                statusCell.appendChild(link);
              }
            } else {
              var msg = (res.json && res.json.error) || "Import failed.";
              showKindleToast(msg, false);
              if (btn) {
                btn.disabled = false;
                btn.innerHTML = origHtml;
              }
            }
          })
          .catch(function () {
            showKindleToast("Network error while importing from Kindle.", false);
            if (btn) {
              btn.disabled = false;
              btn.innerHTML = origHtml;
            }
          });
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    bindDetailSendButtons();
    bindAjaxImportForms();
    pollStatus(false);
    pollTimer = window.setInterval(function () {
      pollStatus(true);
    }, POLL_INTERVAL_MS);
  });

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) {
      pollStatus(true);
    }
  });
})();
