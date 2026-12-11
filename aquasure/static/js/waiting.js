// The "Waiting to send" page: what this device keeps for the server (see docs/offline-design.md).
// Everything shown is read from this device's own storage and put on the page as plain text.
(function () {
  "use strict";

  const frame = document.getElementById("waiting");
  const outbox = window.AquaOutbox;
  if (!frame || !outbox) {
    return;
  }

  const userId = frame.dataset.userId;
  const stateLine = document.getElementById("waiting-state");
  const listBox = document.getElementById("waiting-list");
  const sendButton = document.getElementById("waiting-send");
  const clearButton = document.getElementById("waiting-clear");

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined) {
      node.textContent = text;
    }
    return node;
  }

  function when(iso) {
    return new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  }

  function button(label, style, onClick) {
    const node = element("button", "btn btn-" + style + " btn-sm", label);
    node.type = "button";
    node.addEventListener("click", onClick);
    return node;
  }

  function card(entry) {
    const item = element("li", "waiting-item");
    const head = element("div", "waiting-head");
    head.appendChild(element("strong", "", entry.label));
    const states = {
      waiting: ["Waiting", "status-warn"],
      refused: ["Needs attention", "status-danger"],
      sent: ["Sent", "status-ok"],
    };
    head.appendChild(element("span", "status " + states[entry.status][1], states[entry.status][0]));
    item.appendChild(head);
    item.appendChild(element("p", "waiting-when", "Made " + when(entry.madeAt) + " on this device"));

    if (entry.summary && entry.summary.length) {
      const summary = element("ul", "waiting-summary");
      entry.summary.forEach(function (line) {
        summary.appendChild(element("li", "", line));
      });
      item.appendChild(summary);
    }

    if (entry.status === "refused") {
      const reasons = element("div", "alert alert-error");
      reasons.setAttribute("role", "alert");
      (entry.reasons.length ? entry.reasons : ["The server did not accept this entry."]).forEach(function (reason) {
        reasons.appendChild(element("p", "", reason));
      });
      item.appendChild(reasons);
    }
    if (entry.status === "sent") {
      const done = element("p", "waiting-when", (entry.message || "Accepted by the server.") + " ");
      if (entry.location && entry.location.charAt(0) === "/" && entry.location.charAt(1) !== "/") {
        const link = element("a", "", "Open it");
        link.href = entry.location;
        done.appendChild(link);
      }
      item.appendChild(done);
    }

    const actions = element("p", "waiting-actions");
    if (entry.status === "refused") {
      actions.appendChild(
        button("Try again", "primary", function () {
          outbox.sendAgain(entry.id).then(sendNow);
        })
      );
    }
    if (entry.status !== "sent") {
      actions.appendChild(
        button("Remove", "outline", function () {
          if (window.confirm("Remove this entry from this device? It has not been accepted by the server, and it cannot be brought back.")) {
            outbox.remove(entry.id);
          }
        })
      );
    }
    if (actions.children.length) {
      item.appendChild(actions);
    }
    return item;
  }

  function group(title, entries) {
    if (!entries.length) {
      return;
    }
    listBox.appendChild(element("h2", "waiting-group", title + " (" + entries.length + ")"));
    const list = element("ul", "waiting-list");
    entries.forEach(function (entry) {
      list.appendChild(card(entry));
    });
    listBox.appendChild(list);
  }

  async function render() {
    const mine = (await outbox.all()).filter(function (entry) {
      return entry.userId === userId;
    });
    const refused = mine.filter(function (entry) {
      return entry.status === "refused";
    });
    const waiting = mine.filter(function (entry) {
      return entry.status === "waiting";
    });
    const sent = mine.filter(function (entry) {
      return entry.status === "sent";
    });

    listBox.replaceChildren();
    group("Needs attention", refused);
    group("Waiting to be sent", waiting);
    group("Sent in the last few days", sent.slice().reverse());

    sendButton.hidden = waiting.length === 0;
    clearButton.hidden = sent.length === 0;
    if (!mine.length) {
      stateLine.textContent = "Nothing is waiting on this device. Entries made without internet appear here.";
    } else if (waiting.length) {
      stateLine.textContent = navigator.onLine
        ? "These entries are waiting for the server. They are sent by themselves; press “Send now” to try at once."
        : "There is no connection. These entries are sent by themselves when it is back.";
    } else if (refused.length) {
      stateLine.textContent = "Some entries were not accepted. The reason is shown under each one.";
    } else {
      stateLine.textContent = "Everything made on this device has been sent.";
    }
  }

  async function sendNow() {
    sendButton.disabled = true;
    stateLine.textContent = "Sending…";
    const result = await outbox.sendAll();
    sendButton.disabled = false;
    await render();
    const notes = [];
    if (result.sent) {
      notes.push(result.sent + " sent.");
    }
    if (result.refused) {
      notes.push(result.refused + " not accepted.");
    }
    if (result.signedOut) {
      notes.push("Your sign-in has ended: sign in again and they will be sent.");
    } else if (result.unreachable) {
      notes.push("The server could not be reached. It will be tried again.");
    } else if (result.busy) {
      notes.push("Already sending.");
    }
    if (notes.length) {
      stateLine.textContent = notes.join(" ");
    }
  }

  sendButton.addEventListener("click", sendNow);
  clearButton.addEventListener("click", async function () {
    for (const entry of await outbox.all()) {
      if (entry.userId === userId && entry.status === "sent") {
        await outbox.remove(entry.id);
      }
    }
  });
  outbox.onChange(render);
  window.addEventListener("online", render);
  window.addEventListener("offline", render);
  render();
})();
