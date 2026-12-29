// SPDX-License-Identifier: GPL-3.0-or-later

(() => {
  "use strict";

  const navToggle = document.querySelector("[data-nav-toggle]");
  const nav = document.querySelector("[data-nav]");

  if (navToggle && nav) {
    navToggle.addEventListener("click", () => {
      const open = nav.classList.toggle("is-open");
      navToggle.setAttribute("aria-expanded", String(open));
    });

    nav.addEventListener("click", (event) => {
      if (event.target.closest("a")) {
        nav.classList.remove("is-open");
        navToggle.setAttribute("aria-expanded", "false");
      }
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && nav.classList.contains("is-open")) {
        nav.classList.remove("is-open");
        navToggle.setAttribute("aria-expanded", "false");
        navToggle.focus();
      }
    });
  }

  const docNav = document.querySelector("[data-doc-nav]");
  const docNavToggle = document.querySelector("[data-doc-nav-toggle]");

  if (docNav && docNavToggle) {
    // Without this script the list stays open on narrow screens.
    docNav.classList.add("is-collapsible");
    docNavToggle.addEventListener("click", () => {
      const open = docNav.classList.toggle("is-open");
      docNavToggle.setAttribute("aria-expanded", String(open));
    });

    // Bring the current page into view inside the sidebar, without scrolling the document.
    const current = docNav.querySelector('[aria-current="page"]');
    if (current && docNav.scrollHeight > docNav.clientHeight) {
      docNav.scrollTop = current.offsetTop - docNav.clientHeight / 2;
    }
  }

  document.querySelectorAll("[data-year]").forEach((element) => {
    element.textContent = String(new Date().getFullYear());
  });

  document.querySelectorAll("[data-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
      const target = document.getElementById(button.dataset.copy);
      if (!target) return;

      const text = target.textContent.trim();
      try {
        await navigator.clipboard.writeText(text);
        const previous = button.textContent;
        button.textContent = "Copied";
        window.setTimeout(() => {
          button.textContent = previous;
        }, 1600);
      } catch {
        button.textContent = "Select and copy";
      }
    });
  });

  const releaseTarget = document.querySelector("[data-releases]");
  if (releaseTarget) {
    fetch("releases.json", { cache: "no-store" })
      .then((response) => {
        if (!response.ok) throw new Error("No release data");
        return response.json();
      })
      .then((data) => {
        const releases = Array.isArray(data.releases) ? data.releases : [];
        if (releases.length === 0) return;

        releaseTarget.replaceChildren();
        const list = document.createElement("div");
        list.className = "release-list";

        releases.forEach((release) => {
          const row = document.createElement("div");
          row.className = "release-row";

          const info = document.createElement("div");
          const title = document.createElement("h3");
          title.textContent = release.name || release.version || "Release";
          info.append(title);

          const meta = document.createElement("p");
          meta.className = "release-meta";
          meta.textContent = [release.date, release.version, release.notes]
            .filter(Boolean)
            .join(" · ");
          info.append(meta);

          const links = document.createElement("div");
          links.className = "release-links";
          (release.links || []).forEach((link) => {
            if (!link.href || !link.label) return;
            const anchor = document.createElement("a");
            anchor.href = link.href;
            anchor.textContent = link.label;
            links.append(anchor);
          });

          row.append(info, links);
          list.append(row);
        });

        releaseTarget.append(list);
      })
      .catch(() => {
        // Keep the static fallback: no packaged release yet.
      });
  }
})();
